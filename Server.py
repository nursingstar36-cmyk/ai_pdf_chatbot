import os
import sqlite3
import uuid
import hashlib
from datetime import datetime, timezone

import fitz
from flask import Flask, request, jsonify, render_template
from google import genai
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

DATABASE = "chat_history.db"


def connect_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                file_hash TEXT PRIMARY KEY,
                filename TEXT,
                pdf_text TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                id TEXT PRIMARY KEY,
                title TEXT,
                file_hash TEXT,
                created_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT,
                role TEXT,
                content TEXT,
                created_at TEXT,
                FOREIGN KEY(chat_id) REFERENCES chats(id)
            )
        """)


def now():
    return datetime.now(timezone.utc).isoformat()


def split_text(text, chunk_size=1000, overlap=150):
    chunks = []
    start = 0

    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += chunk_size - overlap

    return chunks

@app.route("/")
def home():
    return render_template("index.html")
@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "online",
        "message": "Flask AI PDF Chatbot is running"
    })


@app.route("/api/upload", methods=["POST"])
def upload_pdf():

    uploaded_file = request.files.get("file")

    if not uploaded_file:
        return jsonify({"error": "Please select a PDF."}), 400

    if not uploaded_file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are allowed."}), 400

    file_bytes = uploaded_file.read()

    if not file_bytes:
        return jsonify({"error": "The uploaded file is empty."}), 400

    file_hash = hashlib.sha256(file_bytes).hexdigest()

    try:
        with connect_db() as conn:

            existing = conn.execute(
                "SELECT * FROM documents WHERE file_hash = ?",
                (file_hash,)
            ).fetchone()

            if existing:
                pdf_text = existing["pdf_text"]

            else:
                document = fitz.open(
                    stream=file_bytes,
                    filetype="pdf"
                )

                pdf_text = "\n".join(
                    page.get_text() for page in document
                )

                document.close()

                if not pdf_text.strip():
                    return jsonify({
                        "error": "No readable text found in this PDF."
                    }), 400

                conn.execute(
                    """INSERT INTO documents
                    (file_hash, filename, pdf_text)
                    VALUES (?, ?, ?)""",
                    (file_hash, uploaded_file.filename, pdf_text)
                )

            chat_id = str(uuid.uuid4())

            conn.execute(
                """INSERT INTO chats
                (id, title, file_hash, created_at)
                VALUES (?, ?, ?, ?)""",
                (
                    chat_id,
                    uploaded_file.filename,
                    file_hash,
                    now()
                )
            )

        return jsonify({
            "success": True,
            "chat_id": chat_id,
            "filename": uploaded_file.filename,
            "message": "PDF uploaded successfully!"
        })

    except Exception:
        app.logger.exception("PDF upload failed")
        return jsonify({
            "error": "PDF processing failed. Please try again."
        }), 500


@app.route("/api/ask", methods=["POST"])
def ask_question():

    data = request.get_json(silent=True) or {}

    chat_id = data.get("chat_id")
    question = data.get("question", "").strip()

    if not chat_id or not question:
        return jsonify({
            "error": "Chat ID and question are required."
        }), 400

    with connect_db() as conn:
        chat = conn.execute(
            "SELECT * FROM chats WHERE id = ?",
            (chat_id,)
        ).fetchone()

        if not chat:
            return jsonify({"error": "Chat not found."}), 404

        document = conn.execute(
            "SELECT pdf_text FROM documents WHERE file_hash = ?",
            (chat["file_hash"],)
        ).fetchone()

    if not document:
        return jsonify({"error": "PDF document not found."}), 404

    api_key = os.environ.get("GEMINI_API_KEY")

    if not api_key:
        return jsonify({
            "error": "Gemini API key is not configured."
        }), 500

    chunks = split_text(document["pdf_text"])

    try:
        vectorizer = TfidfVectorizer(stop_words="english")
        chunk_vectors = vectorizer.fit_transform(chunks)

        question_vector = vectorizer.transform([question])

        similarities = cosine_similarity(
            question_vector,
            chunk_vectors
        ).flatten()

        best_indices = similarities.argsort()[::-1][:3]

        context = "\n\n".join(
            chunks[i] for i in best_indices
        )

    except ValueError:
        context = "\n\n".join(chunks[:3])

    prompt = f"""
Answer using ONLY the PDF context below.
If the answer is absent, say:
I could not find this information in the PDF.

PDF CONTEXT:
{context}

QUESTION:
{question}
"""

    try:
        client = genai.Client(api_key=api_key)

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )

        answer = response.text or "No answer was generated."

        with connect_db() as conn:
            conn.execute(
                """INSERT INTO messages
                (chat_id, role, content, created_at)
                VALUES (?, ?, ?, ?)""",
                (chat_id, "user", question, now())
            )

            conn.execute(
                """INSERT INTO messages
                (chat_id, role, content, created_at)
                VALUES (?, ?, ?, ?)""",
                (chat_id, "assistant", answer, now())
            )

            conn.execute(
                "UPDATE chats SET created_at = ? WHERE id = ?",
                (now(), chat_id)
            )

        return jsonify({
            "success": True,
            "answer": answer
        })

    except Exception:
        app.logger.exception("Gemini request failed")
        return jsonify({
            "error": "AI response failed. Please try again."
        }), 500


@app.route("/api/chats", methods=["GET"])
def get_chats():

    with connect_db() as conn:
        chats = conn.execute(
            "SELECT * FROM chats ORDER BY created_at DESC"
        ).fetchall()

    return jsonify([
        dict(chat) for chat in chats
    ])


@app.route("/api/chats/<chat_id>", methods=["GET"])
def get_chat(chat_id):

    with connect_db() as conn:
        chat = conn.execute(
            "SELECT * FROM chats WHERE id = ?",
            (chat_id,)
        ).fetchone()

        if not chat:
            return jsonify({"error": "Chat not found."}), 404

        messages = conn.execute(
            """SELECT role, content, created_at
            FROM messages WHERE chat_id = ?
            ORDER BY id""",
            (chat_id,)
        ).fetchall()

    return jsonify({
        "chat": dict(chat),
        "messages": [dict(message) for message in messages]
    })


@app.route("/api/chats/<chat_id>", methods=["PATCH"])
def rename_chat(chat_id):

    data = request.get_json(silent=True) or {}
    title = data.get("title", "").strip()

    if not title:
        return jsonify({"error": "Chat title is required."}), 400

    with connect_db() as conn:
        result = conn.execute(
            "UPDATE chats SET title = ? WHERE id = ?",
            (title, chat_id)
        )

        if result.rowcount == 0:
            return jsonify({"error": "Chat not found."}), 404

    return jsonify({
        "success": True,
        "message": "Chat renamed successfully."
    })


@app.route("/api/chats/<chat_id>", methods=["DELETE"])
def delete_chat(chat_id):

    with connect_db() as conn:
        conn.execute(
            "DELETE FROM messages WHERE chat_id = ?",
            (chat_id,)
        )

        result = conn.execute(
            "DELETE FROM chats WHERE id = ?",
            (chat_id,)
        )

        if result.rowcount == 0:
            return jsonify({"error": "Chat not found."}), 404

    return jsonify({
        "success": True,
        "message": "Chat deleted successfully."
    })


@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "error": "PDF is too large. Maximum size is 20 MB."
    }), 413


init_db()

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
