
import os
from dotenv import load_dotenv
from groq import Groq
from rag import retrieve_relevant_chunks

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

def generate_application_email(job_description, tone="medium"):

    resume_context = retrieve_relevant_chunks(job_description)

    context = "\n".join(resume_context)

    prompt = f"""
    You are an expert professional email writer.

    Use the following resume information:
    {context}

    Job Description:
    {job_description}

    Generate a personalized internship application email.

    Length: {tone}

    Rules:
    - Use only information supported by the resume.
    - Highlight relevant skills and projects.
    - Keep the tone professional and natural.
    - Do not invent experience or qualifications.
    - Include a suitable subject line.
    """

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0.5
    )

    return response.choices[0].message.content
