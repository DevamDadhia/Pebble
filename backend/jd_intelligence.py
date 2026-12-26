import base64
import json
import os
import re
from typing import List, Optional
from urllib.parse import urlparse

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, Field

from rag import retrieve_relevant_chunks

load_dotenv()

api_key = os.getenv("GROQ_API_KEY")
if not api_key:
    raise RuntimeError("GROQ_API_KEY is missing.")

client = Groq(api_key=api_key)

TEXT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
VISION_MODEL = os.getenv(
    "GROQ_VISION_MODEL",
    "meta-llama/llama-4-scout-17b-16e-instruct",
)

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


# =========================================================
# PYDANTIC SCHEMAS
# =========================================================

class RoleOverview(BaseModel):
    job_title: str = "Not specified"
    company_name: str = "Not specified"
    employment_type: str = "Not specified"
    location: str = "Not specified"
    duration: str = "Not specified"
    work_mode: str = "Not specified"


class SkillsAndQualifications(BaseModel):
    programming_languages: List[str] = Field(default_factory=list)
    technical_skills: List[str] = Field(default_factory=list)
    frameworks_and_libraries: List[str] = Field(default_factory=list)
    tools_and_technologies: List[str] = Field(default_factory=list)
    educational_qualifications: List[str] = Field(default_factory=list)
    required_experience: str = "Not specified"
    preferred_skills: List[str] = Field(default_factory=list)


class ExternalApplicationForm(BaseModel):
    portal_name: str = "Application Form"
    url: str
    purpose: str = "Submit application"
    verified: bool = True


class JDAnalysisResult(BaseModel):
    input_type: str  # "text" or "image"
    extracted_jd_text: str
    role_overview: RoleOverview
    required_skills: SkillsAndQualifications
    responsibilities: List[str] = Field(default_factory=list)
    application_requirements: List[str] = Field(default_factory=list)
    important_instructions: List[str] = Field(default_factory=list)
    external_application_forms: List[ExternalApplicationForm] = Field(
        default_factory=list
    )
    uncertainty_notes: List[str] = Field(default_factory=list)


class FormFieldSuggestion(BaseModel):
    field_name: str
    suggested_answer: str
    status: str  # "grounded" | "partial" | "missing"
    note: Optional[str] = None


class FormAssistanceResult(BaseModel):
    form_url: str
    form_name: str
    suggestions: List[FormFieldSuggestion] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)


# =========================================================
# IMAGE VALIDATION & MULTIMODAL EXTRACTION
# =========================================================

def detect_image_mime(data: bytes) -> Optional[str]:
    """Inspect magic bytes to validate supported image formats."""
    if len(data) < 12:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def extract_text_from_jd_image(image_bytes: bytes) -> str:
    """Validate image bytes and extract visible JD text & URLs via Groq Vision."""
    if not image_bytes:
        raise ValueError("Uploaded image file is empty.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the 5 MB size limit.")

    mime_type = detect_image_mime(image_bytes)
    if not mime_type:
        raise ValueError(
            "Unsupported or invalid image file. Please upload a valid PNG, JPEG, or WEBP screenshot."
        )

    b64_image = base64.b64encode(image_bytes).decode("utf-8")
    data_url = f"data:{mime_type};base64,{b64_image}"

    try:
        response = client.chat.completions.create(
            model=VISION_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are an exact OCR and document-reading assistant. "
                        "Extract ALL visible text from the job description screenshot verbatim, "
                        "preserving headings, bullet points, email addresses, and any visible URLs. "
                        "Do NOT invent hidden hyperlinks or missing text. If any part is blurry "
                        "or cut off, note it briefly at the end under [UNCLEAR_SECTIONS]."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Extract the complete job description text and any visible URLs from this image.",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url},
                        },
                    ],
                },
            ],
            temperature=0.1,
        )
    except Exception as exc:
        raise RuntimeError(f"Vision extraction failed: {exc}") from exc

    extracted = (response.choices[0].message.content or "").strip()
    if not extracted:
        raise RuntimeError("Could not extract any text from the uploaded image.")
    return extracted


# =========================================================
# UNIFIED JD ANALYSIS PIPELINE
# =========================================================

def _is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _parse_json_response(raw: str) -> dict:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def analyze_job_description(
    *,
    text: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
) -> JDAnalysisResult:
    """Unified multimodal JD analysis for text or screenshot inputs."""
    if image_bytes is not None:
        input_type = "image"
        jd_text = extract_text_from_jd_image(image_bytes)
    elif text and text.strip():
        input_type = "text"
        jd_text = text.strip()
    else:
        raise ValueError("Please provide either a job description text or an image.")

    system_prompt = (
        "You are Pebble AI's Job Description Understanding Assistant. "
        "Analyze the supplied job description and return ONLY valid JSON matching the exact schema. "
        "Ground every field strictly in the supplied text. Never invent company details, "
        "qualifications, or application URLs. Do not treat an ordinary company homepage as an "
        "application form unless the text explicitly indicates it is used to apply."
    )

    user_prompt = f"""Analyze the following job description and return a JSON object with this exact structure:
{{
  "role_overview": {{
    "job_title": "string or 'Not specified'",
    "company_name": "string or 'Not specified'",
    "employment_type": "string or 'Not specified'",
    "location": "string or 'Not specified'",
    "duration": "string or 'Not specified'",
    "work_mode": "Remote | Hybrid | Onsite | Not specified"
  }},
  "required_skills": {{
    "programming_languages": ["..."],
    "technical_skills": ["..."],
    "frameworks_and_libraries": ["..."],
    "tools_and_technologies": ["..."],
    "educational_qualifications": ["..."],
    "required_experience": "string or 'Not specified'",
    "preferred_skills": ["..."]
  }},
  "responsibilities": ["clear concise responsibility points"],
  "application_requirements": ["items applicant must submit or complete"],
  "important_instructions": ["deadlines, email subjects, recruiter instructions, etc."],
  "external_application_forms": [
    {{
      "portal_name": "e.g. Google Forms, Greenhouse, Workday, Company Career Portal",
      "url": "exact URL from text",
      "purpose": "short explanation of what the applicant needs to complete",
      "verified": true
    }}
  ],
  "uncertainty_notes": ["any unclear/ambiguous parts from the source"]
}}

JOB DESCRIPTION:
{jd_text}
"""

    try:
        response = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
        )
        raw_content = response.choices[0].message.content or ""
        data = _parse_json_response(raw_content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LLM returned invalid JSON: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Job description analysis failed: {exc}") from exc

    # Validate & sanitize external URLs
    forms = []
    for item in data.get("external_application_forms", []) or []:
        url = str(item.get("url", "")).strip()
        if not url:
            continue
        is_valid = _is_valid_http_url(url)
        forms.append(
            ExternalApplicationForm(
                portal_name=str(item.get("portal_name") or "Application Form"),
                url=url,
                purpose=str(item.get("purpose") or "Complete application form"),
                verified=bool(item.get("verified", True)) and is_valid,
            )
        )

    return JDAnalysisResult(
        input_type=input_type,
        extracted_jd_text=jd_text,
        role_overview=RoleOverview(**(data.get("role_overview") or {})),
        required_skills=SkillsAndQualifications(**(data.get("required_skills") or {})),
        responsibilities=list(data.get("responsibilities") or []),
        application_requirements=list(data.get("application_requirements") or []),
        important_instructions=list(data.get("important_instructions") or []),
        external_application_forms=forms,
        uncertainty_notes=list(data.get("uncertainty_notes") or []),
    )


# =========================================================
# APPLICATION FORM ASSISTANCE
# =========================================================

DEFAULT_FORM_FIELDS = [
    "Full Name",
    "Email Address",
    "Phone Number",
    "Education",
    "Technical Skills",
    "Projects",
    "Work Experience",
    "Why are you interested in this internship?",
    "Why should we hire you?",
    "Relevant Experience and Achievements",
]


def generate_form_assistance(
    *,
    user_id: int,
    user_name: Optional[str],
    user_email: Optional[str],
    job_description: str,
    form_url: str,
    form_name: str = "Application Form",
    questions: Optional[List[str]] = None,
) -> FormAssistanceResult:
    """Generate resume-grounded answers for external application form fields."""
    if not job_description.strip():
        raise ValueError("Job description context is required.")

    resume_chunks = retrieve_relevant_chunks(
        job_description=job_description,
        user_id=user_id,
        top_k=5,
    )
    if not resume_chunks:
        raise ValueError(
            "No resume has been uploaded for this account. "
            "Please upload your resume before using form assistance."
        )

    resume_context = "\n\n".join(resume_chunks)
    target_fields = [q.strip() for q in (questions or []) if q.strip()] or DEFAULT_FORM_FIELDS

    prompt = f"""You are helping an applicant fill out an external internship application form.
Use ONLY the applicant's profile and resume context below. NEVER fabricate personal details,
phone numbers, GPAs, projects, or work experience. If a field cannot be answered from the
resume/profile, set status to "missing" and explain what is missing.

APPLICANT PROFILE:
- Name: {user_name or "Not provided"}
- Email: {user_email or "Not provided"}

RESUME CONTEXT:
{resume_context}

JOB DESCRIPTION:
{job_description}

FIELDS / QUESTIONS TO ANSWER:
{json.dumps(target_fields, indent=2)}

Return ONLY valid JSON with this exact structure:
{{
  "suggestions": [
    {{
      "field_name": "exact field name",
      "suggested_answer": "concise, ready-to-paste plain text answer (or empty string if missing)",
      "status": "grounded | partial | missing",
      "note": "optional note if partial or missing"
    }}
  ],
  "missing_information": ["list of specific details missing from the resume/profile"]
}}
"""

    try:
        response = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You generate truthful, resume-grounded application form answers "
                        "in valid JSON. Never invent facts."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        data = _parse_json_response(response.choices[0].message.content or "")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LLM returned invalid JSON: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Form assistance generation failed: {exc}") from exc

    suggestions = [
        FormFieldSuggestion(**item) for item in (data.get("suggestions") or [])
    ]
    missing = list(data.get("missing_information") or [])

    return FormAssistanceResult(
        form_url=form_url,
        form_name=form_name,
        suggestions=suggestions,
        missing_information=missing,
    )
