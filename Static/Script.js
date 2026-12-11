const pdfFile = document.getElementById("pdfFile");
const uploadBtn = document.getElementById("uploadBtn");
const uploadStatus = document.getElementById("uploadStatus");
const questionForm = document.getElementById("questionForm");
const questionInput = document.getElementById("questionInput");
const sendBtn = document.getElementById("sendBtn");
const chatMessages = document.getElementById("chatMessages");
const chatHistory = document.getElementById("chatHistory");
const newChatBtn = document.getElementById("newChatBtn");

let currentChatId = null;
let isBusy = false;

function setBusy(value) {
    isBusy = value;
    uploadBtn.disabled = value;
    sendBtn.disabled = value;
}

function showMessage(text, role) {
    const message = document.createElement("div");
    message.className =
        role === "user"
            ? "message user-message"
            : "message bot-message";

    message.textContent = text;
    chatMessages.appendChild(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

function showWelcome() {
    chatMessages.innerHTML = `
        <div class="welcome">
            <h2>Welcome!</h2>
            <p>Upload a PDF to start asking questions.</p>
        </div>
    `;
}

async function loadHistory() {
    chatHistory.textContent = "Loading...";

    try {
        const response = await fetch("/api/chats");

        if (!response.ok) {
            throw new Error("Could not load chat history.");
        }

        const chats = await response.json();
        chatHistory.innerHTML = "";

        if (chats.length === 0) {
            chatHistory.textContent = "No saved conversations yet.";
            return;
        }

        chats.forEach(chat => {
            const item = document.createElement("div");
            item.className = "history-item";

            if (chat.id === currentChatId) {
                item.classList.add("active");
            }

            const title = document.createElement("span");
            title.textContent = chat.title;

            const openBtn = document.createElement("button");
            openBtn.textContent = "Open";
            openBtn.style.marginTop = "8px";
            openBtn.onclick = () => openChat(chat.id);

            const renameBtn = document.createElement("button");
            renameBtn.textContent = "Rename";
            renameBtn.style.marginTop = "8px";
            renameBtn.style.marginLeft = "5px";
            renameBtn.onclick = () => renameChat(chat.id, chat.title);

            const deleteBtn = document.createElement("button");
            deleteBtn.textContent = "Delete";
            deleteBtn.style.marginTop = "8px";
            deleteBtn.style.marginLeft = "5px";
            deleteBtn.style.background = "#dc3545";
            deleteBtn.onclick = () => deleteChat(chat.id);

            item.appendChild(title);
            item.appendChild(document.createElement("br"));
            item.appendChild(openBtn);
            item.appendChild(renameBtn);
            item.appendChild(deleteBtn);

            chatHistory.appendChild(item);
        });

    } catch (error) {
        chatHistory.textContent = error.message;
    }
}

async function uploadPDF() {
    if (isBusy) return;

    const file = pdfFile.files[0];

    if (!file) {
        uploadStatus.textContent = "Please select a PDF first.";
        return;
    }

    if (
        file.type !== "application/pdf" &&
        !file.name.toLowerCase().endsWith(".pdf")
    ) {
        uploadStatus.textContent = "Please select a valid PDF.";
        return;
    }

    const formData = new FormData();
    formData.append("file", file);

    setBusy(true);
    uploadStatus.textContent = "Uploading and processing PDF...";

    try {
        const response = await fetch("/api/upload", {
            method: "POST",
            body: formData
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Upload failed.");
        }

        currentChatId = result.chat_id;

        uploadStatus.textContent = result.message;

        chatMessages.innerHTML = "";
        showMessage(
            "PDF ready: " + result.filename,
            "bot"
        );

        questionInput.disabled = false;
        questionInput.placeholder = "Ask a question about your PDF...";

        await loadHistory();

    } catch (error) {
        uploadStatus.textContent = error.message;
    } finally {
        setBusy(false);
    }
}

async function askQuestion(event) {
    event.preventDefault();

    if (isBusy) return;

    if (!currentChatId) {
        alert("Please upload a PDF first.");
        return;
    }

    const question = questionInput.value.trim();

    if (!question) return;

    showMessage(question, "user");
    questionInput.value = "";

    setBusy(true);
    sendBtn.textContent = "Thinking...";

    try {
        const response = await fetch("/api/ask", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                chat_id: currentChatId,
                question: question
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Could not get an answer.");
        }

        showMessage(result.answer, "bot");

        await loadHistory();

    } catch (error) {
        showMessage("Error: " + error.message, "bot");
    } finally {
        setBusy(false);
        sendBtn.textContent = "Send";
        questionInput.focus();
    }
}

async function openChat(chatId) {
    try {
        const response = await fetch("/api/chats/" + chatId);
        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Could not open chat.");
        }

        currentChatId = chatId;
        chatMessages.innerHTML = "";

        result.messages.forEach(message => {
            showMessage(
                message.content,
                message.role === "user" ? "user" : "bot"
            );
        });

        if (result.messages.length === 0) {
            showMessage("Previous conversation opened.", "bot");
        }

        uploadStatus.textContent =
            "Conversation: " + result.chat.title;

        await loadHistory();

    } catch (error) {
        alert(error.message);
    }
}

async function renameChat(chatId, oldTitle) {
    const newTitle = prompt("Enter a new chat name:", oldTitle);

    if (!newTitle || !newTitle.trim()) return;

    try {
        const response = await fetch("/api/chats/" + chatId, {
            method: "PATCH",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                title: newTitle.trim()
            })
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Rename failed.");
        }

        await loadHistory();

        if (chatId === currentChatId) {
            uploadStatus.textContent =
                "Conversation: " + newTitle.trim();
        }

    } catch (error) {
        alert(error.message);
    }
}

async function deleteChat(chatId) {
    if (!confirm("Are you sure you want to delete this conversation?")) {
        return;
    }

    try {
        const response = await fetch("/api/chats/" + chatId, {
            method: "DELETE"
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Delete failed.");
        }

        if (chatId === currentChatId) {
            currentChatId = null;
            showWelcome();
            uploadStatus.textContent = "Conversation deleted.";
        }

        await loadHistory();

    } catch (error) {
        alert(error.message);
    }
}

function newChat() {
    currentChatId = null;
    pdfFile.value = "";
    uploadStatus.textContent = "";
    showWelcome();

    questionInput.value = "";
    questionInput.placeholder = "Upload a PDF first...";
    loadHistory();
}

uploadBtn.addEventListener("click", uploadPDF);
questionForm.addEventListener("submit", askQuestion);
newChatBtn.addEventListener("click", newChat);

questionInput.disabled = true;

loadHistory();
