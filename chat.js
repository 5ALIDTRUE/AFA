
const API_URL = "http://127.0.0.1:8000";

const chatMessages = document.getElementById("chatMessages");
const chatInput = document.getElementById("chatInput");
const sendBtn = document.getElementById("sendBtn");
const newChatBtn = document.getElementById("newChatBtn");

let history = [];

function addMessage(text, type) {
    const message = document.createElement("div");

    message.className = "message " +
        (type === "user" ? "user-message" : "bot-message");

    message.textContent = text;

    chatMessages.appendChild(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    return message;
}

function showWelcome() {
    chatMessages.innerHTML = `
        <div class="welcome">
            <div class="welcome-icon">🌱</div>
            <h1>أهلاً بك في المساعد الزراعي</h1>
            <p>اسألني عن النباتات، الأمراض، التربة، الري، والأسمدة.</p>
            <div class="suggestions">
                <button class="suggestion">كيف أعتني بنبات الطماطم؟</button>
                <button class="suggestion">ما أسباب اصفرار أوراق النباتات؟</button>
                <button class="suggestion">ما أفضل طريقة لري النباتات؟</button>
            </div>
        </div>
    `;
}

async function sendMessage() {
    const message = chatInput.value.trim();

    if (!message) return;

    addMessage(message, "user");

    chatInput.value = "";
    chatInput.style.height = "auto";

    sendBtn.disabled = true;
    sendBtn.textContent = "...";

    const loading = addMessage("جاري التفكير...", "bot");

    try {
        const response = await fetch(`${API_URL}/api/chat`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                message: message,
                history: history
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.detail || "حدث خطأ أثناء الاتصال بالمساعد");
        }

        loading.textContent = data.reply || data.response || "لم تصل إجابة من المساعد.";

        history.push(
            { role: "user", content: message },
            { role: "assistant", content: loading.textContent }
        );

        history = history.slice(-20);

    } catch (error) {
        loading.textContent = "تعذر الاتصال بالمساعد. تأكد من تشغيل السيرفر ومراجعة مفتاح API.";
        console.error(error);
    }

    sendBtn.disabled = false;
    sendBtn.textContent = "إرسال";
}

sendBtn.addEventListener("click", sendMessage);

chatInput.addEventListener("keydown", function(event) {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});

chatInput.addEventListener("input", function() {
    this.style.height = "auto";
    this.style.height = this.scrollHeight + "px";
});

newChatBtn.addEventListener("click", function() {
    history = [];
    showWelcome();
});

chatMessages.addEventListener("click", function(event) {
    if (event.target.classList.contains("suggestion")) {
        chatInput.value = event.target.textContent;
        sendMessage();
    }
});
