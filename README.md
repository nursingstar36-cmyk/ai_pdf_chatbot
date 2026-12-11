                                                                    #AI PDF Chatbot


An AI-powered PDF question-answering application that allows users to upload PDF documents and ask questions about their content.

Features

- Upload PDF documents.
- Extract text from PDFs.
- Split document text into smaller chunks.
- Search for relevant information using TF-IDF.
- Generate answers using Google Gemini AI.
- Interactive chat interface.
- Answers based only on the uploaded PDF context.
- Handles invalid and unreadable PDFs.

Technologies Used

- Python
- Streamlit
- PyMuPDF
- Scikit-learn
- Google Gemini API

Installation

1. Clone this repository:
   
   "git clone YOUR_GITHUB_REPOSITORY_URL" -  https://github.com/nursingstar36-cmyk/ai_pdf_chatbot/edit/main/README.md

2. Open the project folder.

3. Install dependencies:
   
   "pip install -r requirements.txt"

4. Configure your Gemini API key using Streamlit secrets.

Create ".streamlit/secrets.toml" and add:

"GEMINI_API_KEY = "AQ.Ab8RN6Ig4TsGldngIW- NhW1P4jTwnTNy6Xz00aBeauiHPNUq4A"

5. Run the application:
   
   "streamlit run app.py"

Usage

1. Open the application.
2. Upload a PDF document.
3. Wait for the document to be processed.
4. Ask questions using the chat box.
5. Receive answers based on the uploaded PDF.

Security

Never publish your Gemini API key in the repository or share it publicly.

Project Purpose

This project demonstrates PDF text extraction, document search, AI-powered question answering, and web application development.
