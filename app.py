
import streamlit as st
import fitz
from google import genai
from google.colab import userdata
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

st.set_page_config(
    page_title="AI PDF Chatbot",
    page_icon="📄"
)

st.title("📄 AI PDF Chatbot")
st.write("Upload a PDF and ask questions about its content.")

api_key = userdata.get("GEMINI_API_KEY")
client = genai.Client(api_key=api_key)

uploaded_file = st.file_uploader(
    "Upload your PDF",
    type=["pdf"]
)

if uploaded_file:

    document = fitz.open(stream=uploaded_file.read(), filetype="pdf")

    full_text = ""

    for page in document:
        full_text += page.get_text() + "\n"

    if not full_text.strip():
        st.error("No readable text found in this PDF.")
        st.stop()

    def split_text(text, chunk_size=1000, overlap=150):
        chunks = []
        start = 0

        while start < len(text):
            chunks.append(text[start:start + chunk_size])
            start += chunk_size - overlap

        return chunks

    chunks = split_text(full_text)

    vectorizer = TfidfVectorizer(stop_words="english")
    chunk_vectors = vectorizer.fit_transform(chunks)

    def ask_pdf(question):
        question_vector = vectorizer.transform([question])

        similarities = cosine_similarity(
            question_vector,
            chunk_vectors
        ).flatten()

        best_indices = similarities.argsort()[::-1][:3]

        context = "\n\n".join(
            chunks[i] for i in best_indices
        )

        prompt = f"""
        Answer using ONLY the PDF context below.
        If the answer is absent, say:
        I could not find this information in the PDF.

        PDF CONTEXT:
        {context}

        QUESTION:
        {question}
        """

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )

        return response.text

    st.success("PDF uploaded and processed successfully!")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])

    question = st.chat_input("Ask a question about your PDF")

    if question:
        st.session_state.messages.append({
            "role": "user",
            "content": question
        })

        with st.chat_message("user"):
            st.write(question)

        with st.chat_message("assistant"):
            with st.spinner("Finding your answer..."):
                answer = ask_pdf(question)
                st.write(answer)

        st.session_state.messages.append({
            "role": "assistant",
            "content": answer
        })
