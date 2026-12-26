import json
import os
import re
from typing import List
from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from email_generator import _clean_plain_text_email
from models.outreach import OutreachCampaign, OutreachDraft, OutreachEvent, OutreachProspect
from rag import retrieve_relevant_chunks

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
TEXT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


class ColdEmailOutput(BaseModel):
    subject: str
    body: str
    personalization_reason: str
    resume_evidence: List[str] = Field(default_factory=list)
    company_evidence: List[str] = Field(default_factory=list)


def _parse_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def generate_outreach_draft(
    db: Session,
    prospect: OutreachProspect,
    campaign: OutreachCampaign,
    user_name: str,
) -> OutreachDraft:
    """Generate a personalized, resume-grounded cold email draft for a prospect."""
    company_summary = f"{prospect.company_name}. {prospect.company_description or ''}"
    resume_chunks = retrieve_relevant_chunks(
        job_description=company_summary,
        user_id=prospect.user_id,
        top_k=4,
    )
    if not resume_chunks:
        raise ValueError("No uploaded resume found for this user.")

    resume_context = "\n\n".join(resume_chunks)
    recipient = prospect.contact_name or prospect.contact_role or "Hiring Team"

    prompt = f"""Write a concise, natural, personalized cold internship outreach email.
Use ONLY facts from the applicant's resume and the company research below.
Do NOT use Markdown (no **, *, #, or bullet symbols). Return ONLY valid JSON:
{{
  "subject": "concise professional subject line",
  "body": "plain-text email body addressed to {recipient} and signed by {user_name}",
  "personalization_reason": "why this email is tailored to this company",
  "resume_evidence": ["specific projects/skills from resume used"],
  "company_evidence": ["specific company facts used"]
}}

CAMPAIGN OBJECTIVE: {campaign.objective}
COMPANY: {prospect.company_name} ({prospect.website})
COMPANY RESEARCH: {prospect.company_description or 'Not available'}
TECHNOLOGIES: {prospect.technologies or 'Not specified'}
MATCH REASON: {prospect.match_reason or 'Not available'}

APPLICANT RESUME:
{resume_context}
"""
    resp = client.chat.completions.create(
        model=TEXT_MODEL,
        messages=[
            {"role": "system", "content": "You write truthful, personalized plain-text cold outreach emails in valid JSON."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )
    data = _parse_json(resp.choices[0].message.content or "{}")
    parsed = ColdEmailOutput(**data)

    draft = OutreachDraft(
        prospect_id=prospect.id,
        user_id=prospect.user_id,
        subject=parsed.subject.strip()[:300],
        body=_clean_plain_text_email(parsed.body),
        personalization_reason=parsed.personalization_reason.strip(),
        resume_evidence=json.dumps(parsed.resume_evidence),
        company_evidence=json.dumps(parsed.company_evidence),
        approval_status="pending",
    )
    db.add(draft)
    prospect.status = "draft_generated"
    db.add(
        OutreachEvent(
            prospect_id=prospect.id,
            user_id=prospect.user_id,
            event_type="draft_generated",
            event_details=f"Generated draft: {draft.subject}",
        )
    )
    db.commit()
    db.refresh(draft)
    return draft
