📄 AI PDF Chatbot – Flask API & Gemini AI

An AI-powered PDF chatbot that allows users to upload PDF documents, ask questions, and receive intelligent answers based on the document's content.

Built using Python, Flask, Google Gemini AI, PyMuPDF, and SQLite.

🚀 Live Demo

Try the application here:

👉 https://ai-pdf-chatbot-2-jq10.onrender.com

✨ Features

- 📁 PDF document uploading
- 🤖 AI-powered question answering using Google Gemini
- 🔍 Intelligent document retrieval using TF-IDF and Cosine Similarity
- 📖 PDF text extraction using PyMuPDF
- 🖼️ OCR support for scanned PDF documents
- 💬 Interactive document-based conversations
- 💾 Chat history management using SQLite
- 🔌 Flask-based REST API backend
- 📚 Support for large PDF documents (deployment configuration dependent)

🛠️ Technology Stack

Technology| Purpose
Python| Core programming language
Flask| Backend and REST API
Google Gemini AI| AI-generated responses
PyMuPDF| PDF text extraction
Scikit-learn| TF-IDF and similarity search
SQLite| Chat history and data storage
OCR / Tesseract| Scanned document text recognition
Render| Cloud deployment

⚙️ How It Works

1. User uploads a PDF document.
2. The backend extracts text from the PDF.
3. OCR is used when scanned-document processing is required.
4. Extracted text is processed into smaller chunks.
5. TF-IDF and Cosine Similarity help retrieve relevant document content.
6. Relevant context is sent to Gemini AI.
7. Gemini generates an answer based on the document.
8. Chat history can be stored and managed using SQLite.

🧪 How to Test

1. Open the live demo:
   https://ai-pdf-chatbot-2-jq10.onrender.com
2. Upload a PDF document.
3. Wait for processing to complete.
4. Ask questions about the uploaded document.
5. Review the generated answers.

Tip: Start with a small text-based PDF for your first test.

💻 Run Locally

1. Clone the repository

git clone https://github.com/nursingstar36-cmyk/ai_pdf_chatbot.git

2. Enter the project directory

cd ai_pdf_chatbot

3. Install dependencies

pip install -r requirements.txt

4. Configure environment variables

Create a ".env" file and add your Gemini API key:

GEMINI_API_KEY=your_gemini_api_key

Never publish your actual API key on GitHub.

5. Start the Flask application

python app.py

Open your local application using the host and port configured in your Flask application.

🔐 Security

- API keys should be stored securely in environment variables.
- Do not commit secret credentials to GitHub.
- Configure production deployment settings appropriately.

🎯 Project Purpose

This project demonstrates practical development skills in:

- Python backend development
- Flask REST API development
- AI integration
- PDF processing and document retrieval
- OCR integration
- Database management
- Cloud application deployment

👨‍💻 Developer

Python | Flask | AI Application Development

GitHub: https://github.com/nursingstar36-cmyk

Live Project: https://ai-pdf-chatbot-2-jq10.onrender.com

---

⭐ If you find this project interesting, consider starring the repository!

Interested in AI chatbot development or PDF automation? Feel free to connect.
