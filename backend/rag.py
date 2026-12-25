
import os

from pathlib import Path

from dotenv import load_dotenv
from fastembed import TextEmbedding
from pypdf import PdfReader
from docx import Document
from supabase import create_client


# ============================================================
# ENVIRONMENT CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR.parent / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
    raise RuntimeError(
        "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is missing."
    )

supabase = create_client(
    SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY
)


# ============================================================
# FASTEMBED CONFIGURATION
# ============================================================

embedding_model = TextEmbedding(
    model_name="BAAI/bge-small-en-v1.5"
)


# ============================================================
# RESUME TEXT EXTRACTION
# ============================================================

def extract_resume_text(file_path: str) -> str:
    """
    Extract text from PDF or DOCX resume files.
    """

    path = Path(file_path)
    extension = path.suffix.lower()

    if extension == ".pdf":

        reader = PdfReader(file_path)

        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages
        )

    elif extension == ".docx":

        document = Document(file_path)

        text = "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
        )

    else:
        raise ValueError(
            "Only PDF and DOCX files are supported."
        )

    return text.strip()


# ============================================================
# RESUME TEXT CHUNKING
# ============================================================

def split_resume_into_chunks(
    text: str,
    chunk_size: int = 100,
    overlap: int = 20
) -> list:

    """
    Split resume text into overlapping word chunks.
    """

    words = text.split()

    if not words:
        return []

    if overlap >= chunk_size:
        raise ValueError(
            "Overlap must be smaller than chunk size."
        )

    chunks = []

    start = 0

    while start < len(words):

        end = start + chunk_size

        chunk = " ".join(words[start:end])

        if chunk.strip():
            chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


# ============================================================
# EMBEDDING GENERATION
# ============================================================

def generate_embeddings(texts: list) -> list:
    """
    Generate 384-dimensional embeddings using FastEmbed.
    """

    if not texts:
        return []

    embeddings = list(
        embedding_model.embed(texts)
    )

    return [
        embedding.tolist()
        for embedding in embeddings
    ]


# ============================================================
# STORE USER-SPECIFIC RESUME CHUNKS
# ============================================================

def store_resume_chunks(
    chunks: list,
    user_id
) -> None:

    """
    Store resume chunks in Supabase PostgreSQL.

    Each user's chunks are isolated using user_id.
    Previous chunks are replaced when a new resume
    is uploaded.
    """

    if not chunks:
        raise ValueError(
            "No resume text chunks available to store."
        )

    user_id = int(user_id)

    embeddings = generate_embeddings(chunks)

    records = []

    for i, chunk in enumerate(chunks):

        records.append({
            "user_id": user_id,
            "chunk_index": i,
            "content": chunk,
            "embedding": embeddings[i]
        })

    # Insert or update the user's chunks.
    response = (
        supabase
        .table("resume_chunks")
        .upsert(
            records,
            on_conflict="user_id,chunk_index"
        )
        .execute()
    )

    # Remove leftover chunks from an older,
    # longer resume.
    (
        supabase
        .table("resume_chunks")
        .delete()
        .eq("user_id", user_id)
        .gte("chunk_index", len(chunks))
        .execute()
    )

    print(
        f"Stored {len(chunks)} resume chunks "
        f"for user {user_id} in Supabase."
    )


# ============================================================
# RETRIEVE USER-SPECIFIC RESUME CONTEXT
# ============================================================

def retrieve_relevant_chunks(
    job_description: str,
    user_id,
    top_k: int = 3
) -> list:

    """
    Retrieve relevant resume chunks using Supabase
    pgvector cosine similarity.

    Results are restricted to the current user.
    """

    user_id = int(user_id)

    if not job_description.strip():
        return []

    # Generate embedding for the job description.
    query_embedding = generate_embeddings(
        [job_description]
    )[0]

    # Convert embedding to pgvector-compatible format.
    embedding_string = (
        "[" +
        ",".join(str(value) for value in query_embedding) +
        "]"
    )

    # Call the Supabase PostgreSQL search function.
    response = supabase.rpc(
        "match_resume_chunks",
        {
            "query_embedding": embedding_string,
            "match_user_id": user_id,
            "match_count": top_k
        }
    ).execute()

    results = response.data or []

    documents = [
        item["content"]
        for item in results
        if item.get("content")
    ]

    print(
        f"Retrieved {len(documents)} resume chunks "
        f"for user {user_id}."
    )

    return documents
