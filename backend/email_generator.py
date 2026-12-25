
import os

from dotenv import load_dotenv
from groq import Groq

from rag import retrieve_relevant_chunks


# =========================================================
# ENVIRONMENT
# =========================================================

load_dotenv()

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise RuntimeError("GROQ_API_KEY is missing.")

client = Groq(api_key=api_key)

MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-120b"
)


# =========================================================
# APPLICATION EMAIL GENERATION
# =========================================================

def generate_application_email(
    job_description: str,
    tone: str = "medium",
    user_id: int = None
) -> str:

    if user_id is None:
        raise ValueError(
            "A user_id is required to retrieve resume information."
        )

    resume_context = retrieve_relevant_chunks(
        job_description=job_description,
        user_id=user_id,
        top_k=3
    )

    if not resume_context:
        raise ValueError(
            "No resume has been uploaded for this account. "
            "Please upload your resume before generating an email."
        )

    context = "\n\n".join(resume_context)

    prompt = f"""
You are an expert professional internship application email writer.

Use the following resume information as the only source
of information about the applicant.

RESUME INFORMATION:
{context}

JOB DESCRIPTION:
{job_description}

Generate a personalized internship application email.

LENGTH:
{tone}

RULES:
- Use only information supported by the resume.
- Highlight relevant skills and projects.
- Keep the tone professional and natural.
- Do not invent experience or qualifications.
- Do not claim skills that are not supported by the resume.
- Include a suitable subject line.
- Make the email relevant to the supplied job description.
- Return the email content directly.
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.5
    )

    return response.choices[0].message.content
