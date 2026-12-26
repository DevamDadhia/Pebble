import json
from typing import List
from sqlalchemy.orm import Session

from models.outreach import OutreachCampaign, OutreachEvent, OutreachProspect
from services.search_service import search_tavily
from services.website_extractor import fetch_page_info, is_blocked_domain, normalize_domain


def discover_companies_for_campaign(db: Session, campaign: OutreachCampaign) -> List[OutreachProspect]:
    """Discover relevant companies via Tavily, deduplicate by domain, and store prospects."""
    tech = campaign.preferred_technologies or ""
    loc = campaign.target_location or ""
    industries = campaign.target_industries or "AI startups technology companies"
    queries = [
        f"{industries} {tech} {loc} official website".strip(),
        f"{industries} {tech} {loc} careers internship".strip(),
    ]

    existing_urls = {
        p.website
        for p in db.query(OutreachProspect.website)
        .filter(OutreachProspect.campaign_id == campaign.id)
        .all()
    }

    discovered: List[OutreachProspect] = []
    for query in queries:
        if len(discovered) >= campaign.max_prospects:
            break
        results = search_tavily(query, max_results=min(10, campaign.max_prospects))
        for item in results:
            if len(discovered) >= campaign.max_prospects:
                break
            raw_url = (item.get("url") or "").strip()
            if not raw_url or is_blocked_domain(raw_url):
                continue

            domain_url = normalize_domain(raw_url)
            if not domain_url or domain_url in existing_urls:
                continue

            page_info = fetch_page_info(domain_url)
            title = (item.get("title") or page_info.get("title") or domain_url).split("|")[0].split("-")[0].strip()
            snippet = (item.get("content") or page_info.get("description") or "").strip()
            combined_text = f"{title} {snippet} {raw_url}".lower()

            internship_status = (
                "confirmed_internship"
                if any(k in combined_text for k in ("intern", "internship", "careers", "hiring"))
                else "speculative_outreach"
            )

            prospect = OutreachProspect(
                campaign_id=campaign.id,
                user_id=campaign.user_id,
                company_name=title[:200] or domain_url,
                website=domain_url,
                company_description=snippet[:2000] if snippet else None,
                industry=campaign.target_industries,
                technologies=campaign.preferred_technologies,
                internship_status=internship_status,
                careers_url=page_info.get("careers_url") or (raw_url if "career" in raw_url.lower() else None),
                research_sources=json.dumps([raw_url]),
                status="discovered",
            )
            db.add(prospect)
            db.flush()

            db.add(
                OutreachEvent(
                    prospect_id=prospect.id,
                    user_id=campaign.user_id,
                    event_type="company_discovered",
                    event_details=f"Discovered via Tavily query: {query}",
                )
            )
            existing_urls.add(domain_url)
            discovered.append(prospect)

    db.commit()
    return discovered
