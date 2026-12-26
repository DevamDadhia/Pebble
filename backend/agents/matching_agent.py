import json
import os
import re
from dotenv import load_dotenv
from groq import Groq
from sqlalchemy.orm import Session

from models.outreach import OutreachEvent, OutreachProspect
from rag import retrieve_relevant_chunks

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
TEXT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def _parse_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def match_prospect_to_resume(db: Session, prospect: OutreachProspect) -> OutreachProspect:
    """Score and explain how well the user's resume matches the researched company."""
    company_summary = (
        f"{prospect.company_name}. {prospect.company_description or ''} "
        f"Technologies: {prospect.technologies or ''}"
    ).strip()

    resume_chunks = retrieve_relevant_chunks(
        job_description=company_summary,
        user_id=prospect.user_id,
        top_k=4,
    )
    if not resume_chunks:
        prospect.match_score = 0
        prospect.match_reason = "No uploaded resume found for matching."
        db.commit()
        return prospect

    resume_context = "\n\n".join(resume_chunks)
    prompt = f"""Compare the applicant's resume with the target company and return ONLY valid JSON:
{{
  "match_score": 0 to 100 integer,
  "match_reason": "2-3 sentence explanation grounded in specific resume projects/skills and company work"
}}
Do not award high scores merely for generic 'AI' keywords.

COMPANY:
{company_summary}

RESUME:
{resume_context}
"""
    try:
        resp = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=[
                {"role": "system", "content": "You are an objective technical recruiter. Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
        )
        data = _parse_json(resp.choices[0].message.content or "{}")
        score = int(data.get("match_score", 50))
        prospect.match_score = max(0, min(100, score))
        prospect.match_reason = str(data.get("match_reason") or "").strip()[:1500]
    except Exception:
        prospect.match_score = 50
        prospect.match_reason = "Partial match based on available profile and company summary."

    prospect.status = "matched"
    db.add(
        OutreachEvent(
            prospect_id=prospect.id,
            user_id=prospect.user_id,
            event_type="resume_matched",
            event_details=f"Match score: {prospect.match_score}/100",
        )
    )
    db.commit()
    db.refresh(prospect)
    return prospect
