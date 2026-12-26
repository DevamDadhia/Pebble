import json
import os
import re
from typing import Dict, List
from dotenv import load_dotenv
from groq import Groq
from sqlalchemy.orm import Session

from models.outreach import OutreachEvent, OutreachProspect
from services.search_service import search_tavily
from services.website_extractor import fetch_page_info

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))
TEXT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def _parse_json(raw: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def research_prospect(db: Session, prospect: OutreachProspect) -> OutreachProspect:
    """Research a prospect using its official website and Tavily, grounded in source URLs."""
    sources: List[str] = []
    try:
        sources = json.loads(prospect.research_sources or "[]")
    except Exception:
        sources = []

    site_info = fetch_page_info(prospect.website)
    if prospect.website not in sources:
        sources.append(prospect.website)

    snippets: List[str] = []
    if site_info.get("title") or site_info.get("description"):
        snippets.append(
            f"Official Site ({prospect.website}): {site_info.get('title', '')} - {site_info.get('description', '')}"
        )

    try:
        tavily_hits = search_tavily(f"{prospect.company_name} AI ML products tech stack", max_results=3)
        for hit in tavily_hits:
            url = hit.get("url")
            content = hit.get("content")
            if url and url not in sources:
                sources.append(url)
            if content:
                snippets.append(f"Source ({url}): {content[:500]}")
    except Exception:
        pass

    context = "\n".join(snippets) or (prospect.company_description or prospect.company_name)

    prompt = f"""Analyze the following public information about {prospect.company_name} ({prospect.website}).
Return ONLY valid JSON with:
{{
  "company_description": "concise 2-3 sentence summary of what the company does and its AI/ML work",
  "industry": "primary industry",
  "technologies": "comma-separated documented technologies/frameworks, or 'Not publicly specified'"
}}
Do not invent facts not present in the sources.

SOURCES:
{context}
"""
    try:
        resp = client.chat.completions.create(
            model=TEXT_MODEL,
            messages=[
                {"role": "system", "content": "You are a factual company research analyst. Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
        )
        data = _parse_json(resp.choices[0].message.content or "{}")
        prospect.company_description = (data.get("company_description") or prospect.company_description or "")[:2000]
        prospect.industry = (data.get("industry") or prospect.industry or "")[:150]
        prospect.technologies = (data.get("technologies") or prospect.technologies or "")[:500]
    except Exception:
        pass

    prospect.research_sources = json.dumps(sources[:10])
    prospect.status = "researched"
    db.add(
        OutreachEvent(
            prospect_id=prospect.id,
            user_id=prospect.user_id,
            event_type="company_researched",
            event_details=f"Researched using {len(sources)} source(s).",
        )
    )
    db.commit()
    db.refresh(prospect)
    return prospect
