import os
import io
import re
import uuid
import hashlib
import sqlite3
from datetime import datetime, timezone

import fitz
from flask import Flask, request, jsonify, render_template_string
from google import genai
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# ============================================================
# CONFIGURATION
# ============================================================

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB target

DATABASE_PATH = os.environ.get("DATABASE_PATH", "chat_history.db")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
MAX_PDF_PAGES = 2000
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180
TOP_K_CHUNKS = 5

# ============================================================
# DATABASE
# ============================================================

def connect_db():
    conn = sqlite3.connect(DATABASE_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with connect_db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            file_hash TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            extracted_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            filename TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(file_hash) REFERENCES documents(file_hash)
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(chat_id) REFERENCES chats(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_messages_chat_id ON messages(chat_id);
        CREATE INDEX IF NOT EXISTS idx_chats_updated_at ON chats(updated_at);
        """)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ============================================================
# PDF EXTRACTION AND OCR
# ============================================================

def split_text(text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []

    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start + chunk_size // 2:
                end = boundary
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [chunk for chunk in chunks if chunk]


def extract_pdf_text(pdf_bytes):
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError("This file is not a valid PDF.") from exc

    if document.page_count == 0:
        document.close()
        raise ValueError("The PDF has no pages.")

    if document.page_count > MAX_PDF_PAGES:
        document.close()
        raise ValueError(f"The PDF has too many pages. Maximum: {MAX_PDF_PAGES}.")

    pages_text = []
    try:
        for page in document:
            page_text = page.get_text("text").strip()

            # OCR is attempted when a page has little or no selectable text.
            if len(page_text) < 30:
                try:
                    text_page = page.get_textpage_ocr(
                        language="eng",
                        dpi=150,
                        full=True
                    )
                    ocr_text = page.get_text("text", textpage=text_page).strip()
                    if len(ocr_text) > len(page_text):
                        page_text = ocr_text
                except Exception as ocr_error:
                    raise RuntimeError(
                        "OCR could not run. Install Tesseract OCR and English language data "
                        "on your hosting server, then try again."
                    ) from ocr_error

            if page_text:
                pages_text.append(page_text)
    finally:
        document.close()

    extracted = "\n\n".join(pages_text).strip()
    if not extracted:
        raise ValueError(
            "No readable text was found in this PDF. If it is scanned, check that "
            "Tesseract OCR is installed on the server."
        )
    return extracted


# ============================================================
# AI ANSWERING
# ============================================================

def get_relevant_context(document_text, question):
    chunks = split_text(document_text)
    if not chunks:
        return ""

    if len(chunks) == 1:
        return chunks[0]

    try:
        vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            max_features=30000
        )
        matrix = vectorizer.fit_transform(chunks + [question])
        scores = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
        best_indexes = scores.argsort()[-TOP_K_CHUNKS:][::-1]
        selected = [chunks[i] for i in best_indexes if scores[i] > 0]
        return "\n\n".join(selected) if selected else "\n\n".join(chunks[:TOP_K_CHUNKS])
    except Exception:
        return "\n\n".join(chunks[:TOP_K_CHUNKS])


def generate_answer(document_text, question, previous_messages):
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is missing from the server environment variables.")

    context = get_relevant_context(document_text, question)
    if not context:
        raise RuntimeError("No readable PDF text is available.")

    history = []
    for message in previous_messages[-8:]:
        role = "User" if message["role"] == "user" else "Assistant"
        history.append(f"{role}: {message['content']}")

    prompt = f"""
You are an accurate assistant that answers questions about an uploaded PDF.

Rules:
- Answer using the PDF context below.
- If the answer is not present in the provided context, clearly say that you could not find it in the PDF.
- Do not invent facts, page numbers, quotations, or citations.
- Explain clearly and use bullet points when helpful.

Previous conversation:
{chr(10).join(history)}

PDF context:
{context}

User question:
{question}
"""
    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt
    )
    answer = getattr(response, "text", None)
    if not answer:
        raise RuntimeError("Gemini returned an empty response. Please try again.")
    return answer.strip()


# ============================================================
# WEB INTERFACE (FLASK ONLY - NO STREAMLIT)
# ============================================================

HTML_PAGE = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI PDF Chatbot</title>
<style>
:root{font-family:Inter,Arial,sans-serif;color:#172033;background:#f4f6fb}
*{box-sizing:border-box}body{margin:0;min-height:100vh}
header{background:#172554;color:white;padding:18px 22px;font-size:20px;font-weight:700}
.layout{display:grid;grid-template-columns:280px 1fr;min-height:calc(100vh - 60px)}
aside{background:white;border-right:1px solid #e4e8f0;padding:16px;overflow:auto}
main{padding:22px;max-width:1000px;width:100%;margin:0 auto}
button,input{font:inherit}button{border:0;border-radius:9px;padding:10px 13px;cursor:pointer;background:#2563eb;color:white}
button:disabled{opacity:.55;cursor:not-allowed}
.secondary{background:#e8eefc;color:#1e40af}.danger{background:#fee2e2;color:#991b1b}
.newchat{width:100%;margin-bottom:14px}
.chatitem{display:flex;gap:6px;margin:7px 0;align-items:center}
.chatitem .open{background:#f1f5f9;color:#172033;text-align:left;flex:1;overflow:hidden;text-overflow:ellipsis}
.panel{background:white;border:1px solid #e4e8f0;border-radius:14px;padding:18px;margin-bottom:16px}
h2{margin:0 0 12px;font-size:20px}.muted{color:#64748b;font-size:13px}
input[type=file],input[type=text]{width:100%;padding:11px;border:1px solid #cbd5e1;border-radius:9px;background:white}
.row{display:flex;gap:9px}.row>*{min-width:0}
#messages{display:flex;flex-direction:column;gap:12px;margin:15px 0}
.message{padding:13px 15px;border-radius:12px;max-width:90%;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.5}
.user{background:#dbeafe;align-self:flex-end}.assistant{background:#f1f5f9;align-self:flex-start}
#questionForm{display:flex;gap:9px}#question{flex:1}
.status{margin-top:9px;font-size:13px;color:#475569;white-space:pre-wrap}
@media(max-width:700px){.layout{grid-template-columns:1fr}aside{border-right:0;border-bottom:1px solid #e4e8f0;max-height:230px}.chatitem{display:inline-flex;width:100%}main{padding:13px}.message{max-width:96%}}
</style>
</head>
<body>
<header>📄 AI PDF Chatbot</header>
<div class="layout">
<aside>
<button class="newchat" onclick="newChat()">＋ New chat</button>
<div class="muted">YOUR CHAT HISTORY</div>
<div id="chatList"></div>
</aside>
<main>
<section class="panel">
<h2>Upload a PDF</h2>
<p class="muted">Upload a PDF and ask questions about its contents. Maximum target: 100 MB.</p>
<input id="pdfFile" type="file" accept=".pdf,application/pdf">
<div style="margin-top:10px"><button id="uploadBtn" onclick="uploadPDF()">Upload PDF</button></div>
<div id="uploadStatus" class="status"></div>
</section>
<section class="panel">
<div class="row" style="align-items:center;justify-content:space-between">
<h2 id="currentTitle">New conversation</h2>
<button class="secondary" onclick="renameChat()">Rename</button>
</div>
<div id="currentFile" class="muted">Upload a PDF to begin.</div>
<div id="messages"></div>
<form id="questionForm" onsubmit="sendQuestion(event)">
<input id="question" type="text" placeholder="Ask a question about your PDF..." autocomplete="off">
<button id="sendBtn" type="submit">Send</button>
</form>
<div id="chatStatus" class="status"></div>
</section>
</main>
</div>
<script>
let currentChatId = null;
let currentFilename = null;

async function api(url, options={}) {
  const response = await fetch(url, options);
  let data = {};
  try { data = await response.json(); } catch(e) {}
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function showStatus(id, text){ document.getElementById(id).textContent = text || ""; }
function addMessage(role, content){
  const box=document.createElement("div");
  box.className="message "+(role==="user"?"user":"assistant");
  box.textContent=content;
  document.getElementById("messages").appendChild(box);
}
function clearConversation(){
  currentChatId=null; currentFilename=null;
  document.getElementById("messages").innerHTML="";
  document.getElementById("currentTitle").textContent="New conversation";
  document.getElementById("currentFile").textContent="Upload a PDF to begin.";
  document.getElementById("question").disabled=true;
  document.getElementById("sendBtn").disabled=true;
}
async function newChat(){ clearConversation(); showStatus("chatStatus",""); }
async function loadChats(){
  try{
    const data=await api("/api/chats");
    const list=document.getElementById("chatList"); list.innerHTML="";
    data.chats.forEach(chat=>{
      const row=document.createElement("div"); row.className="chatitem";
      const open=document.createElement("button"); open.className="open";
      open.textContent=chat.title; open.onclick=()=>openChat(chat.id);
      const del=document.createElement("button"); del.className="danger"; del.textContent="×";
      del.title="Delete chat"; del.onclick=()=>deleteChat(chat.id);
      row.append(open,del); list.appendChild(row);
    });
  }catch(e){showStatus("chatStatus","Could not load chat history: "+e.message);}
}
async function openChat(id){
  try{
    const data=await api("/api/chats/"+encodeURIComponent(id));
    currentChatId=data.chat.id; currentFilename=data.chat.filename;
    document.getElementById("currentTitle").textContent=data.chat.title;
    document.getElementById("currentFile").textContent="PDF: "+data.chat.filename;
    document.getElementById("messages").innerHTML="";
    data.messages.forEach(m=>addMessage(m.role,m.content));
    document.getElementById("question").disabled=false;
    document.getElementById("sendBtn").disabled=false;
    showStatus("chatStatus","");
  }catch(e){showStatus("chatStatus",e.message);}
}
async function uploadPDF(){
  const file=document.getElementById("pdfFile").files[0];
  if(!file){showStatus("uploadStatus","Please select a PDF first.");return;}
  if(!file.name.toLowerCase().endsWith(".pdf")){showStatus("uploadStatus","Please choose a PDF file.");return;}
  if(file.size>100*1024*1024){showStatus("uploadStatus","The selected file is larger than 100 MB.");return;}
  const button=document.getElementById("uploadBtn"); button.disabled=true;
  showStatus("uploadStatus","Uploading and processing PDF. Large or scanned files may take some time...");
  try{
    const form=new FormData(); form.append("file",file);
    const data=await api("/api/upload",{method:"POST",body:form});
    currentChatId=data.chat_id; currentFilename=data.filename;
    document.getElementById("currentTitle").textContent=data.title;
    document.getElementById("currentFile").textContent="PDF: "+data.filename;
    document.getElementById("messages").innerHTML="";
    document.getElementById("question").disabled=false;
    document.getElementById("sendBtn").disabled=false;
    showStatus("uploadStatus","PDF uploaded successfully.");
    await loadChats();
  }catch(e){showStatus("uploadStatus",e.message);}
  finally{button.disabled=false;}
}
async function sendQuestion(event){
  event.preventDefault();
  const input=document.getElementById("question"); const question=input.value.trim();
  if(!question||!currentChatId)return;
  input.value=""; addMessage("user",question);
  const button=document.getElementById("sendBtn"); button.disabled=true;
  showStatus("chatStatus","Thinking...");
  try{
    const data=await api("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({chat_id:currentChatId,question})});
    addMessage("assistant",data.answer); showStatus("chatStatus","");
    await loadChats();
  }catch(e){addMessage("assistant","Error: "+e.message);showStatus("chatStatus",e.message);}
  finally{button.disabled=false;input.focus();}
}
async function renameChat(){
  if(!currentChatId){showStatus("chatStatus","Upload a PDF or open a chat first.");return;}
  const title=prompt("Enter a new chat name:",document.getElementById("currentTitle").textContent);
  if(!title||!title.trim())return;
  try{
    await api("/api/chats/"+encodeURIComponent(currentChatId),{
      method:"PATCH",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({title:title.trim()})
    });
    document.getElementById("currentTitle").textContent=title.trim();
    await loadChats();
  }catch(e){showStatus("chatStatus",e.message);}
}
async function deleteChat(id){
  if(!confirm("Delete this chat and its messages?"))return;
  try{
    await api("/api/chats/"+encodeURIComponent(id),{method:"DELETE"});
    if(currentChatId===id)clearConversation();
    await loadChats();
  }catch(e){showStatus("chatStatus",e.message);}
}
clearConversation();
loadChats();
</script>
</body>
</html>
"""


@app.route("/", methods=["GET"])
def home():
    return render_template_string(HTML_PAGE)


# ============================================================
# API ROUTES
# ============================================================

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "application": "Flask AI PDF Chatbot"})


@app.route("/api/upload", methods=["POST"])
def upload_pdf():
    if "file" not in request.files:
        return jsonify({"error": "No PDF file was provided."}), 400

    uploaded = request.files["file"]
    if not uploaded.filename:
        return jsonify({"error": "Please select a PDF file."}), 400

    filename = uploaded.filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if not filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are accepted."}), 400

    pdf_bytes = uploaded.read()
    if not pdf_bytes:
        return jsonify({"error": "The uploaded file is empty."}), 400
    if len(pdf_bytes) > 100 * 1024 * 1024:
        return jsonify({"error": "PDF exceeds the 100 MB upload limit."}), 413

    file_hash = hashlib.sha256(pdf_bytes).hexdigest()

    try:
        with connect_db() as conn:
            existing = conn.execute(
                "SELECT file_hash FROM documents WHERE file_hash = ?",
                (file_hash,)
            ).fetchone()

        if not existing:
            extracted_text = extract_pdf_text(pdf_bytes)
            with connect_db() as conn:
                conn.execute(
                    """INSERT OR IGNORE INTO documents
                       (file_hash, filename, extracted_text, created_at)
                       VALUES (?, ?, ?, ?)""",
                    (file_hash, filename, extracted_text, now_iso())
                )

        chat_id = str(uuid.uuid4())
        title = os.path.splitext(filename)[0][:100] or "New chat"
        timestamp = now_iso()

        with connect_db() as conn:
            conn.execute(
                """INSERT INTO chats
                   (id, title, file_hash, filename, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (chat_id, title, file_hash, filename, timestamp, timestamp)
            )

        return jsonify({
            "success": True,
            "chat_id": chat_id,
            "title": title,
            "filename": filename,
            "message": "PDF uploaded and processed successfully."
        }), 201

    except (ValueError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        app.logger.exception("PDF upload failed")
        return jsonify({"error": "PDF upload failed because of a server error."}), 500


@app.route("/api/ask", methods=["POST"])
def ask_question():
    data = request.get_json(silent=True) or {}
    chat_id = str(data.get("chat_id", "")).strip()
    question = str(data.get("question", "")).strip()

    if not chat_id or not question:
        return jsonify({"error": "chat_id and question are required."}), 400
    if len(question) > 10000:
        return jsonify({"error": "Question is too long."}), 400

    with connect_db() as conn:
        chat = conn.execute(
            """SELECT c.id, c.file_hash
               FROM chats c WHERE c.id = ?""",
            (chat_id,)
        ).fetchone()

        if not chat:
            return jsonify({"error": "Chat not found."}), 404

        document = conn.execute(
            "SELECT extracted_text FROM documents WHERE file_hash = ?",
            (chat["file_hash"],)
        ).fetchone()

        previous = conn.execute(
            """SELECT role, content FROM messages
               WHERE chat_id = ? ORDER BY id ASC""",
            (chat_id,)
        ).fetchall()

    if not document:
        return jsonify({"error": "The PDF text for this chat was not found."}), 404

    try:
        answer = generate_answer(
            document["extracted_text"],
            question,
            [dict(row) for row in previous]
        )
        timestamp = now_iso()
        with connect_db() as conn:
            conn.execute(
                """INSERT INTO messages (chat_id, role, content, created_at)
                   VALUES (?, 'user', ?, ?)""",
                (chat_id, question, timestamp)
            )
            conn.execute(
                """INSERT INTO messages (chat_id, role, content, created_at)
                   VALUES (?, 'assistant', ?, ?)""",
                (chat_id, answer, timestamp)
            )
            conn.execute(
                "UPDATE chats SET updated_at = ? WHERE id = ?",
                (timestamp, chat_id)
            )
        return jsonify({"success": True, "answer": answer})
    except Exception as exc:
        app.logger.exception("Question answering failed")
        return jsonify({"error": str(exc)}), 500


@app.route("/api/chats", methods=["GET"])
def list_chats():
    with connect_db() as conn:
        rows = conn.execute(
            """SELECT id, title, filename, created_at, updated_at
               FROM chats ORDER BY updated_at DESC"""
        ).fetchall()
    return jsonify({"chats": [dict(row) for row in rows]})


@app.route("/api/chats/<chat_id>", methods=["GET", "PATCH", "DELETE"])
def chat_detail(chat_id):
    if request.method == "GET":
        with connect_db() as conn:
            chat = conn.execute(
                """SELECT id, title, filename, created_at, updated_at
                   FROM chats WHERE id = ?""",
                (chat_id,)
            ).fetchone()
            if not chat:
                return jsonify({"error": "Chat not found."}), 404
            messages = conn.execute(
                """SELECT role, content, created_at FROM messages
                   WHERE chat_id = ? ORDER BY id ASC""",
                (chat_id,)
            ).fetchall()
        return jsonify({
            "chat": dict(chat),
            "messages": [dict(row) for row in messages]
        })

    if request.method == "PATCH":
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        if not title:
            return jsonify({"error": "A chat title is required."}), 400
        if len(title) > 100:
            return jsonify({"error": "Chat title must be 100 characters or fewer."}), 400
        with connect_db() as conn:
            result = conn.execute(
                "UPDATE chats SET title = ?, updated_at = ? WHERE id = ?",
                (title, now_iso(), chat_id)
            )
            if result.rowcount == 0:
                return jsonify({"error": "Chat not found."}), 404
        return jsonify({"success": True, "title": title})

    # Delete messages first, then the parent chat (foreign-key safe).
    with connect_db() as conn:
        exists = conn.execute(
            "SELECT file_hash FROM chats WHERE id = ?", (chat_id,)
        ).fetchone()
        if not exists:
            return jsonify({"error": "Chat not found."}), 404

        conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        conn.execute(
            """DELETE FROM documents
               WHERE file_hash NOT IN (SELECT file_hash FROM chats)"""
        )
    return jsonify({"success": True, "message": "Chat deleted successfully."})


# ============================================================
# ERROR HANDLING AND STARTUP
# ============================================================

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({"error": "PDF is too large. Maximum allowed size is 100 MB."}), 413


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "API endpoint not found."}), 404
    return "Page not found", 404


init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
