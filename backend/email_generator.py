
import os
import re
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
# EMAIL TONE CONFIGURATION
# =========================================================

TONE_INSTRUCTIONS = {
    "concise": """
Write a concise and professional email.

- Keep it short and meaningful.
- Highlight only the most relevant qualifications.
- Avoid unnecessary explanations.
- Prefer 2-3 short paragraphs.
""",

    "direct": """
Write a direct, confident, and professional email.

- Clearly state the internship position being applied for.
- Explain why the applicant is suitable.
- Highlight relevant skills and projects.
- Avoid unnecessary introductions and exaggerated language.
""",

    "expressive": """
Write a warm, engaging, and professional email.

- Show genuine enthusiasm for the opportunity.
- Connect the applicant's relevant experience with the role.
- Use natural and personable language.
- Remain professional without sounding overly formal or exaggerated.
"""
}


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

    # Retrieve relevant resume information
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

    # Normalize selected tone
    selected_tone = (tone or "concise").strip().lower()

    # Backward compatibility with older tone values
    tone_aliases = {
        "short": "concise",
        "brief": "concise",
        "medium": "direct",
        "normal": "direct",
        "long": "expressive"
    }

    selected_tone = tone_aliases.get(
        selected_tone,
        selected_tone
    )

    tone_instruction = TONE_INSTRUCTIONS.get(
        selected_tone,
        TONE_INSTRUCTIONS["concise"]
    )

    # Email generation prompt
    prompt = f"""
You are a professional internship application email writer.

Your task is to write a polished, personalized email
using the applicant's resume and the supplied job description.

RESUME INFORMATION:
{context}

JOB DESCRIPTION:
{job_description}

SELECTED WRITING STYLE:
{selected_tone}

WRITING INSTRUCTIONS:
{tone_instruction}

CONTENT REQUIREMENTS:
- Use only information supported by the resume.
- Highlight relevant skills, projects, and experience.
- Connect the applicant's background to the internship.
- Do not invent qualifications, achievements, or experience.
- Do not repeat the entire job description.
- Use natural, professional English.
- Avoid generic and exaggerated statements.
- Do not add unsupported personal details.

STRICT EMAIL FORMATTING RULES:
- Return clean plain-text email content.
- Do not use Markdown.
- Never use **, *, #, backticks, or Markdown headings.
- Do not use decorative symbols or unnecessary separators.
- Do not use Markdown bullet points.
- Do not wrap the email in code blocks.
- Use normal paragraphs with clear line breaks.
- Keep the greeting and closing professional.
- Do not include explanations before or after the email.

OUTPUT FORMAT:
Subject: A suitable professional email subject

Dear Hiring Team,

[Email body]

Best regards,
[Applicant Name]

Return only the email content.
"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You write professional internship application "
                    "emails. Follow the requested tone and strict "
                    "plain-text formatting rules. Never use Markdown."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.3
    )

    generated_email = response.choices[0].message.content

    if not generated_email:
        raise RuntimeError(
            "The AI could not generate an email. Please try again."
        )

    return _clean_plain_text_email(generated_email)


def _clean_plain_text_email(text: str) -> str:
    """Strip any residual Markdown formatting and normalize indentation."""
    # Remove fenced code blocks if the model wrapped the email
    text = re.sub(r"^```[a-zA-Z]*\n?", "", text.strip())
    text = re.sub(r"\n?```$", "", text)

    # Remove Markdown headings (e.g. ## Section)
    text = re.sub(r"(?m)^#{1,6}\s+", "", text)

    # Remove bold/italic markers (**text**, __text__, *text*)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"(?<!\w)\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", text)

    # Remove inline backticks
    text = text.replace("`", "")

    # Indent any unindented bullet lines cleanly
    text = re.sub(r"(?m)^[-*•]\s+", "  - ", text)

    # Collapse 3+ consecutive newlines into 2
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()
