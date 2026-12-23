
from pypdf import PdfReader
from docx import Document
from pathlib import Path
from fastembed import TextEmbedding
import chromadb

#Initialize embedding model
embedding_model = TextEmbedding(
    model_name="BAAI/bge-small-en-v1.5"
)

def extract_resume_text(file_path: str) -> str:
    path = Path(file_path)
    extension = path.suffix.lower()

    if extension == ".pdf":
        reader = PdfReader(file_path)

        text = ""
        for page in reader.pages:
            text += page.extract_text() or ""

        return text.strip()

    elif extension == ".docx":
        document = Document(file_path)

        text = "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )

        return text.strip()

    else:
        raise ValueError("Only PDF and DOCX files are supported.")


def split_resume_into_chunks(text, chunk_size=100, overlap=20):
    words = text.split()
    chunks = []

    start = 0

    while start < len(words):
        end = start + chunk_size

        chunk = " ".join(words[start:end])
        chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


def generate_embeddings(chunks):
    embeddings = list(embedding_model.embed(chunks))
    return embeddings


# Initialize persistent ChromaDB
client = chromadb.PersistentClient(path="chroma_db")

collection = client.get_or_create_collection(
    name="resume_data",
    metadata={"hnsw:space": "cosine"}
)


def store_resume_chunks(chunks):
    embeddings = generate_embeddings(chunks)

    collection.upsert(
        ids=[f"chunk_{i}" for i in range(len(chunks))],
        documents=chunks,
        embeddings=[embedding.tolist() for embedding in embeddings]
    )


def retrieve_relevant_chunks(job_description, top_k=3):
    query_embedding = generate_embeddings([job_description])[0]

    results = collection.query(
        query_embeddings=[query_embedding.tolist()],
        n_results=min(top_k, collection.count())
    )

    return results["documents"][0] if results["documents"] else []