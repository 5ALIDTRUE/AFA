
const API_URL = "http://127.0.0.1:8000";

const $ = id => document.getElementById(id);

let currentHistory = [];
let conversations = JSON.parse(
    localStorage.getItem("afaConversations") || "[]"
);
let selectedImage = null;
let currentConversationId = null;

// التنقل بين الصفحات

const pageTitles = {
    home: "الرئيسية",
    assistant: "المساعد الزراعي",
    diagnose: "تشخيص الأمراض",
    discover: "اكتشف النباتات",
    care: "العناية بالنباتات",
    settings: "الإعدادات"
};

function showPage(page) {
    document.querySelectorAll(".page").forEach(section => {
        section.classList.remove("active");
    });

    const target = $(page + "Page");
    if (!target) return;

    target.classList.add("active");
    $("pageName").textContent = pageTitles[page] || "الرئيسية";

    document.querySelectorAll(".nav-item[data-page]").forEach(button => {
        button.classList.toggle(
            "active",
            button.dataset.page === page
        );
    });

    closeSidebar();
}

document.querySelectorAll("[data-page]").forEach(button => {
    button.addEventListener("click", () => {
        showPage(button.dataset.page);
    });
});

document.querySelectorAll("[data-go]").forEach(button => {
    button.addEventListener("click", () => {
        showPage(button.dataset.go);
    });
});

// القائمة الجانبية

function openSidebar() {
    $("sidebar").classList.add("open");
    $("mobileOverlay").classList.add("show");
}

function closeSidebar() {
    $("sidebar").classList.remove("open");
    $("mobileOverlay").classList.remove("show");
}

$("menuBtn").addEventListener("click", openSidebar);
$("closeSidebar").addEventListener("click", closeSidebar);
$("mobileOverlay").addEventListener("click", closeSidebar);

// اسم المستخدم

function loadName() {
    const name = localStorage.getItem("afaUsername") || "مستخدم AFA";
    $("profileName").textContent = name;
    $("usernameInput").value = name === "مستخدم AFA" ? "" : name;
}

$("saveName").addEventListener("click", () => {
    const name = $("usernameInput").value.trim();

    if (!name) {
        alert("اكتب اسم المستخدم أولاً.");
        return;
    }

    localStorage.setItem("afaUsername", name);
    loadName();
    alert("تم حفظ الاسم بنجاح.");
});

// الوضع الليلي

function loadTheme() {
    const dark = localStorage.getItem("afaTheme") === "dark";

    document.body.classList.toggle("dark", dark);
    $("themeBtn").textContent = dark ? "☀" : "☾";
}

$("themeBtn").addEventListener("click", () => {
    const dark = document.body.classList.toggle("dark");

    localStorage.setItem("afaTheme", dark ? "dark" : "light");
    $("themeBtn").textContent = dark ? "☀" : "☾";
});

// إنشاء الرسائل

function addMessage(text, type = "bot") {
    const message = document.createElement("div");

    message.className = type === "user"
        ? "message user-message"
        : "message bot-message";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = type === "user" ? "👤" : "🌱";

    const content = document.createElement("div");
    content.className = "message-content";

    const title = document.createElement("strong");
    title.textContent = type === "user" ? "أنت" : "AFA Assistant";

    const paragraph = document.createElement("p");
    paragraph.textContent = text;

    content.appendChild(title);
    content.appendChild(paragraph);

    message.appendChild(avatar);
    message.appendChild(content);

    $("chatMessages").appendChild(message);
    $("chatMessages").scrollTop = $("chatMessages").scrollHeight;
}

function showTyping() {
    const typing = document.createElement("div");

    typing.className = "typing";
    typing.id = "typingIndicator";
    typing.textContent = "AFA يكتب الآن...";

    $("chatMessages").appendChild(typing);
}

function removeTyping() {
    const typing = $("typingIndicator");
    if (typing) typing.remove();
}

// إرسال الرسائل

async function sendMessage() {
    const message = $("chatInput").value.trim();

    if (!message) return;

    $("chatInput").value = "";
    $("chatInput").style.height = "auto";

    addMessage(message, "user");

    const previousHistory = [...currentHistory];

    currentHistory.push({
        role: "user",
        text: message
    });

    showTyping();
    $("sendBtn").disabled = true;

    try {
        const response = await fetch(`${API_URL}/api/chat`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message,
                history: previousHistory
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "حدث خطأ أثناء الاتصال.");
        }

        removeTyping();

        addMessage(data.reply, "bot");

        currentHistory.push({
            role: "model",
            text: data.reply
        });

        saveConversation();

    } catch (error) {
        removeTyping();

        addMessage(
            error.message.includes("Failed to fetch")
                ? "لم أستطع الاتصال بالخادم. تأكد أن Python يعمل."
                : error.message,
            "bot"
        );

        currentHistory = previousHistory;

    } finally {
        $("sendBtn").disabled = false;
        $("chatInput").focus();
    }
}

$("sendBtn").addEventListener("click", sendMessage);

$("chatInput").addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});

$("chatInput").addEventListener("input", () => {
    $("chatInput").style.height = "auto";

    $("chatInput").style.height =
        Math.min($("chatInput").scrollHeight, 130) + "px";
});

// حفظ المحادثات

function saveConversation() {
    if (currentHistory.length === 0) return;

    const firstMessage = currentHistory.find(
        item => item.role === "user"
    );

    if (!firstMessage) return;

    const id = currentConversationId || Date.now();

    const conversation = {
        id,
        title: firstMessage.text.slice(0, 35),
        messages: currentHistory,
        updated: Date.now()
    };

    const index = conversations.findIndex(item => item.id === id);

    if (index >= 0) {
        conversations[index] = conversation;
    } else {
        conversations.unshift(conversation);
    }

    conversations = conversations.slice(0, 30);
    currentConversationId = id;

    localStorage.setItem(
        "afaConversations",
        JSON.stringify(conversations)
    );

    renderHistory();
}

function renderHistory() {
    const list = $("historyList");
    list.innerHTML = "";

    conversations.forEach(conversation => {
        const button = document.createElement("button");

        button.className = "history-item";
        button.textContent = "▤ " + conversation.title;

        button.addEventListener("click", () => {
            openConversation(conversation.id);
        });

        list.appendChild(button);
    });
}

function openConversation(id) {
    const conversation = conversations.find(
        item => item.id === id
    );

    if (!conversation) return;

    currentConversationId = id;
    currentHistory = [...conversation.messages];

    $("chatMessages").innerHTML = "";

    currentHistory.forEach(message => {
        addMessage(
            message.text,
            message.role === "user" ? "user" : "bot"
        );
    });

    showPage("assistant");
}

function newChat() {
    currentHistory = [];
    currentConversationId = null;

    $("chatMessages").innerHTML = "";

    addMessage(
        "أهلاً بك! أنا مساعدك الزراعي الذكي. كيف أستطيع مساعدتك اليوم؟",
        "bot"
    );

    showPage("assistant");
}

$("newChat").addEventListener("click", newChat);

// مسح المحادثات

$("clearHistory").addEventListener("click", () => {
    if (!confirm("هل تريد مسح جميع المحادثات السابقة؟")) return;

    conversations = [];
    currentHistory = [];
    currentConversationId = null;

    localStorage.removeItem("afaConversations");

    renderHistory();
    newChat();
});

// اختيار صورة النبات

$("plantImage").addEventListener("change", event => {
    const file = event.target.files[0];

    if (!file) return;

    const allowed = [
        "image/jpeg",
        "image/png",
        "image/webp"
    ];

    if (!allowed.includes(file.type)) {
        alert("اختر صورة JPG أو PNG أو WEBP.");
        event.target.value = "";
        return;
    }

    if (file.size > 8 * 1024 * 1024) {
        alert("حجم الصورة أكبر من 8 ميجابايت.");
        event.target.value = "";
        return;
    }

    selectedImage = file;

    const preview = $("imagePreview");

    if (preview.dataset.objectUrl) {
        URL.revokeObjectURL(preview.dataset.objectUrl);
    }

    const objectUrl = URL.createObjectURL(file);

    preview.src = objectUrl;
    preview.dataset.objectUrl = objectUrl;
    preview.style.display = "block";

    $("diagnoseBtn").disabled = false;
    $("diagnoseResult").style.display = "none";
});

// تحليل صورة النبات

$("diagnoseBtn").addEventListener("click", async () => {
    if (!selectedImage) return;

    const button = $("diagnoseBtn");
    const result = $("diagnoseResult");

    const formData = new FormData();
    formData.append("file", selectedImage);

    button.disabled = true;
    button.textContent = "جارٍ تحليل الصورة...";

    result.style.display = "block";
    result.textContent = "انتظر قليلاً، يتم تحليل صورة النبات...";

    try {
        const response = await fetch(`${API_URL}/api/diagnose`, {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "فشل تحليل الصورة.");
        }

        result.textContent = data.reply;

    } catch (error) {
        result.textContent = error.message.includes("Failed to fetch")
            ? "تعذر الاتصال بالخادم. تأكد أن Python يعمل."
            : error.message;

    } finally {
        button.disabled = false;
        button.textContent = "ابدأ التحليل";
    }
});

// البحث في دليل النباتات

$("searchBtn").addEventListener("click", searchPlants);

$("plantSearch").addEventListener("keydown", event => {
    if (event.key === "Enter") searchPlants();
});

function searchPlants() {
    const query = $("plantSearch").value.trim().toLowerCase();

    const cards = document.querySelectorAll(
        "#plantResults .plant-card"
    );

    let visibleCount = 0;

    cards.forEach(card => {
        const matches = !query ||
            card.textContent.toLowerCase().includes(query);

        card.style.display = matches ? "block" : "none";

        if (matches) visibleCount++;
    });

    let emptyMessage = $("emptyPlants");

    if (!emptyMessage) {
        emptyMessage = document.createElement("p");
        emptyMessage.id = "emptyPlants";
        emptyMessage.style.color = "var(--muted)";

        $("plantResults").after(emptyMessage);
    }

    emptyMessage.textContent = visibleCount === 0
        ? "لم نجد نباتاً بهذا الاسم في الدليل الحالي."
        : "";
}

// تشغيل الإعدادات عند فتح الموقع

loadName();
loadTheme();
renderHistory();
