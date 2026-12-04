
import os
import base64
import httpx
import hashlib
import hmac
import secrets
import json
import time
import psycopg

from psycopg.rows import dict_row
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# =========================
# إعدادات المشروع
# =========================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

# تنظيف اسم الموديل من المسافات أو models/ الزائدة
MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.5-flash-lite"
).strip()

if MODEL.startswith("models/"):
    MODEL = MODEL[len("models/"):]

MODEL = MODEL.strip()

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SECRET_KEY = os.getenv("AFA_SECRET_KEY", "")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/"
    f"v1beta/models/{MODEL}:generateContent"
)

# =========================
# إنشاء التطبيق
# =========================

app = FastAPI(
    title="AFA - AI For Agriculture",
    description="مساعد زراعي ذكي باستخدام الذكاء الاصطناعي",
    version="2.2.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# قاعدة بيانات PostgreSQL
# =========================

def get_db():
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL غير موجود في Environment Variables"
        )

    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row
    )


def initialize_database():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGSERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_login TEXT
            )
        """)


initialize_database()


def current_time():
    return datetime.now(timezone.utc).isoformat()


# =========================
# تشفير كلمات المرور
# =========================

def hash_password(password):
    salt = secrets.token_bytes(16)

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        310000
    )

    return (
        base64.b64encode(salt).decode()
        + "$"
        + base64.b64encode(hashed).decode()
    )


def verify_password(password, stored_hash):
    try:
        salt_text, hash_text = stored_hash.split("$")

        salt = base64.b64decode(salt_text)
        expected = base64.b64decode(hash_text)

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            310000
        )

        return hmac.compare_digest(actual, expected)

    except Exception:
        return False


# =========================
# نظام تسجيل الدخول
# =========================

def create_token(email, role):
    if not SECRET_KEY:
        raise HTTPException(
            status_code=500,
            detail="AFA_SECRET_KEY غير موجود في إعدادات البيئة."
        )

    payload = {
        "email": email,
        "role": role,
        "expires": int(time.time()) + (7 * 24 * 60 * 60)
    }

    encoded = base64.urlsafe_b64encode(
        json.dumps(payload).encode()
    ).decode().rstrip("=")

    signature = hmac.new(
        SECRET_KEY.encode(),
        encoded.encode(),
        hashlib.sha256
    ).hexdigest()

    return encoded + "." + signature


def verify_token(token):
    try:
        encoded, signature = token.split(".")

        expected_signature = hmac.new(
            SECRET_KEY.encode(),
            encoded.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_signature):
            raise ValueError("Invalid signature")

        padded = encoded + "=" * (-len(encoded) % 4)

        payload = json.loads(
            base64.urlsafe_b64decode(padded)
        )

        if payload["expires"] < int(time.time()):
            raise ValueError("Expired token")

        return payload

    except Exception:
        raise HTTPException(
            status_code=401,
            detail="تسجيل الدخول مطلوب أو انتهت الجلسة."
        )


def get_current_user(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="يجب تسجيل الدخول أولاً."
        )

    token = authorization.replace("Bearer ", "", 1)

    return verify_token(token)


# =========================
# نماذج البيانات
# =========================

class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ChatRequest(BaseModel):
    message: str
    history: list = []


# =========================
# إعداد المساعد الزراعي
# =========================

SYSTEM_PROMPT = """
أنت AFA، مساعد زراعي ذكي ومتخصص في الزراعة.

مهمتك:
- مساعدة المستخدمين في زراعة النباتات.
- تشخيص أمراض النباتات بشكل مبدئي.
- تقديم نصائح الري والتسميد.
- شرح أنواع التربة وتحسين جودتها.
- التعرف على النباتات.
- تقديم حلول لمشاكل المحاصيل والآفات.

قواعد الإجابة:
- تحدث باللغة العربية الواضحة.
- اجعل الإجابات منظمة وسهلة الفهم.
- استخدم عناوين ونقاط عند الحاجة.
- اسأل المستخدم عن تفاصيل إضافية إذا كانت ضرورية.
- لا تدّعِ أن التشخيص من الصور مؤكد.
- لا تعطِ جرعات مبيدات خطرة أو غير موثوقة.
- إذا كان السؤال خارج مجال الزراعة، وضح تخصصك بلطف.
"""


# =========================
# الاتصال بـ Gemini
# =========================

async def ask_gemini(contents):

    if not API_KEY:
        raise HTTPException(
            status_code=500,
            detail="لم يتم إعداد مفتاح Gemini."
        )

    if not MODEL:
        raise HTTPException(
            status_code=500,
            detail="اسم موديل Gemini غير موجود."
        )

    payload = {
        "systemInstruction": {
            "parts": [
                {
                    "text": SYSTEM_PROMPT
                }
            ]
        },
        "contents": contents,
        "generationConfig": {
            "maxOutputTokens": 2048
        }
    }

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": API_KEY
    }

    try:
        async with httpx.AsyncClient(timeout=90) as client:

            response = await client.post(
                GEMINI_URL,
                headers=headers,
                json=payload
            )

        if response.status_code != 200:

            print(
                "Gemini error:",
                response.status_code,
                response.text
            )

            raise HTTPException(
                status_code=502,
                detail="حدث خطأ أثناء الاتصال بالذكاء الاصطناعي."
            )

        data = response.json()

        candidates = data.get("candidates", [])

        if not candidates:
            print("Gemini returned no candidates:", data)

            raise HTTPException(
                status_code=502,
                detail="لم يصل رد من الذكاء الاصطناعي."
            )

        parts = candidates[0].get(
            "content", {}
        ).get("parts", [])

        answer = "".join(
            part.get("text", "")
            for part in parts
            if part.get("text")
        )

        if not answer:
            raise HTTPException(
                status_code=502,
                detail="وصل رد فارغ من الذكاء الاصطناعي."
            )

        return answer

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="انتهت مهلة الاتصال بالذكاء الاصطناعي."
        )

    except httpx.RequestError:
        raise HTTPException(
            status_code=502,
            detail="تعذر الاتصال بخدمة الذكاء الاصطناعي."
        )


# =========================
# الصفحة الرئيسية
# =========================

@app.get("/")
async def home():
    return {
        "message": "Welcome to AFA",
        "project": "AI For Agriculture",
        "status": "running",
        "version": "2.2.0"
    }


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "project": "AFA"
    }


# =========================
# إنشاء حساب جديد
# =========================

@app.post("/api/auth/register")
async def register(request: RegisterRequest):

    name = request.name.strip()
    email = request.email.strip().lower()

    if not name or len(name) > 80:
        raise HTTPException(
            status_code=400,
            detail="اكتب اسماً صحيحاً."
        )

    if "@" not in email or len(email) > 150:
        raise HTTPException(
            status_code=400,
            detail="البريد الإلكتروني غير صحيح."
        )

    if len(request.password) < 8:
        raise HTTPException(
            status_code=400,
            detail="كلمة المرور يجب أن تكون 8 أحرف على الأقل."
        )

    if not SECRET_KEY:
        raise HTTPException(
            status_code=500,
            detail="إعدادات تسجيل الدخول غير مكتملة."
        )

    try:
        with get_db() as db:

            cursor = db.execute("""
                INSERT INTO users
                (name, email, password_hash, created_at)
                VALUES (%s, %s, %s, %s)
                RETURNING id
            """, (
                name,
                email,
                hash_password(request.password),
                current_time()
            ))

            user_id = cursor.fetchone()["id"]

    except psycopg.errors.UniqueViolation:
        raise HTTPException(
            status_code=409,
            detail="هذا البريد الإلكتروني مسجل بالفعل."
        )

    token = create_token(email, "user")

    return {
        "message": "تم إنشاء الحساب بنجاح.",
        "token": token,
        "user": {
            "id": user_id,
            "name": name,
            "email": email,
            "role": "user"
        }
    }


# =========================
# تسجيل الدخول
# =========================

@app.post("/api/auth/login")
async def login(request: LoginRequest):

    email = request.email.strip().lower()

    if not SECRET_KEY:
        raise HTTPException(
            status_code=500,
            detail="إعدادات تسجيل الدخول غير مكتملة."
        )

    # حساب المدير
    if (
        ADMIN_EMAIL
        and ADMIN_PASSWORD
        and email == ADMIN_EMAIL
        and hmac.compare_digest(
            request.password,
            ADMIN_PASSWORD
        )
    ):
        return {
            "message": "تم تسجيل دخول المدير.",
            "token": create_token(email, "admin"),
            "user": {
                "name": "Admin",
                "email": email,
                "role": "admin"
            }
        }

    with get_db() as db:

        user = db.execute(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        ).fetchone()

        if not user or not verify_password(
            request.password,
            user["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="البريد الإلكتروني أو كلمة المرور غير صحيحة."
            )

        db.execute(
            "UPDATE users SET last_login = %s WHERE id = %s",
            (current_time(), user["id"])
        )

    return {
        "message": "تم تسجيل الدخول بنجاح.",
        "token": create_token(email, "user"),
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": "user"
        }
    }


# =========================
# معرفة الحساب الحالي
# =========================

@app.get("/api/auth/me")
async def my_account(
    authorization: str = Header(None)
):

    account = get_current_user(authorization)

    return {
        "email": account["email"],
        "role": account["role"]
    }


# =========================
# لوحة تحكم المدير
# =========================

@app.get("/api/admin/users")
async def admin_users(
    authorization: str = Header(None)
):

    account = get_current_user(authorization)

    if (
        account["role"] != "admin"
        or account["email"] != ADMIN_EMAIL
    ):
        raise HTTPException(
            status_code=403,
            detail="ليس لديك صلاحية دخول لوحة التحكم."
        )

    with get_db() as db:

        users = db.execute("""
            SELECT id, name, email, created_at, last_login
            FROM users
            ORDER BY id DESC
        """).fetchall()

    return {
        "total_users": len(users),
        "users": [dict(user) for user in users]
    }


# =========================
# المساعد الزراعي
# =========================

@app.post("/api/chat")
async def chat(request: ChatRequest):

    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="اكتب رسالة أولاً."
        )

    contents = []

    for item in request.history[-10:]:

        if not isinstance(item, dict):
            continue

        role = item.get("role")

        if role == "assistant":
            role = "model"

        message_text = item.get(
            "content",
            item.get("text", "")
        )

        if role in ("user", "model") and message_text:

            contents.append({
                "role": role,
                "parts": [
                    {
                        "text": str(message_text)
                    }
                ]
            })

    contents.append({
        "role": "user",
        "parts": [
            {
                "text": request.message.strip()
            }
        ]
    })

    answer = await ask_gemini(contents)

    return {
        "reply": answer
    }


# =========================
# تشخيص أمراض النباتات بالصور
# =========================

@app.post("/api/diagnose")
async def diagnose(
    file: UploadFile = File(...)
):

    allowed_types = [
        "image/jpeg",
        "image/png",
        "image/webp"
    ]

    if file.content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail="ارفع صورة JPG أو PNG أو WEBP."
        )

    image_data = await file.read()

    if not image_data:
        raise HTTPException(
            status_code=400,
            detail="الصورة فارغة."
        )

    if len(image_data) > 8 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="حجم الصورة يجب ألا يتجاوز 8 ميجابايت."
        )

    encoded_image = base64.b64encode(
        image_data
    ).decode("utf-8")

    prompt = """
    أنت مساعد زراعي متخصص.

    حلل صورة النبات باللغة العربية.

    المطلوب:
    1. حدد نوع النبات إن أمكن.
    2. صف الأعراض الظاهرة.
    3. اذكر الأسباب المحتملة للمشكلة.
    4. اقترح خطوات آمنة للعلاج والعناية.
    5. اذكر طرق الوقاية.

    إذا كانت الصورة غير واضحة أو لا تحتوي على نبات،
    وضح ذلك للمستخدم.

    لا تقدم تشخيصاً مؤكداً من الصورة وحدها.
    لا تقترح جرعات مبيدات خطرة أو غير موثوقة.
    """

    contents = [
        {
            "role": "user",
            "parts": [
                {
                    "text": prompt
                },
                {
                    "inlineData": {
                        "mimeType": file.content_type,
                        "data": encoded_image
                    }
                }
            ]
        }
    ]

    answer = await ask_gemini(contents)

    return {
        "reply": answer
    }
