
import os
import base64
import httpx

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# تحميل متغيرات البيئة
load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/"
    f"models/{MODEL}:generateContent"
)

app = FastAPI(
    title="AFA - AI For Agriculture",
    description="مساعد زراعي ذكي باستخدام الذكاء الاصطناعي",
    version="1.0.0"
)

# إعداد الاتصال مع الواجهة الأمامية
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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

class ChatRequest(BaseModel):
    message: str
    history: list = []


async def ask_gemini(contents):
    if not API_KEY:
        raise HTTPException(
            status_code=500,
            detail="لم يتم إعداد مفتاح Gemini في ملف .env"
        )

    payload = {
        "system_instruction": {
            "parts": [
                {"text": SYSTEM_PROMPT}
            ]
        },
        "contents": contents,
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 2048
        }
    }

    try:
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                GEMINI_URL,
                params={"key": API_KEY},
                json=payload
            )

        if response.status_code != 200:
            print("Gemini error:", response.text)

            raise HTTPException(
                status_code=502,
                detail="حدث خطأ أثناء الاتصال بالذكاء الاصطناعي."
            )

        data = response.json()

        answer = (
            data["candidates"][0]["content"]["parts"][0]["text"]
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

    except (KeyError, IndexError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="لم يصل رد صالح من الذكاء الاصطناعي."
        )


# الصفحة الرئيسية
@app.get("/")
async def home():
    return {
        "message": "Welcome to AFA",
        "status": "running"
    }


# اختبار السيرفر
@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "project": "AFA"
    }


# المساعد الزراعي
@app.post("/api/chat")
async def chat(request: ChatRequest):

    if not request.message.strip():
        raise HTTPException(
            status_code=400,
            detail="اكتب رسالة أولاً."
        )

    contents = []

    # إضافة سجل المحادثة السابقة
    for item in request.history[-10:]:

        role = item.get("role")

        # دعم أسماء الأدوار القادمة من الواجهة
        if role == "assistant":
            role = "model"

        # دعم content و text
        message_text = item.get(
            "content",
            item.get("text", "")
        )

        if role in ("user", "model") and message_text:
            contents.append({
                "role": role,
                "parts": [
                    {"text": str(message_text)}
                ]
            })

    # إضافة السؤال الحالي
    contents.append({
        "role": "user",
        "parts": [
            {"text": request.message}
        ]
    })

    answer = await ask_gemini(contents)

    return {
        "reply": answer
    }


# تشخيص أمراض النباتات بالصور
@app.post("/api/diagnose")
async def diagnose(file: UploadFile = File(...)):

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

    if len(image_data) == 0:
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
                {"text": prompt},
                {
                    "inline_data": {
                        "mime_type": file.content_type,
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
