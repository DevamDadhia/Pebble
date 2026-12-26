from sqlalchemy.orm import Session

from models.outreach import OutreachEvent, OutreachProspect
from services.website_extractor import fetch_page_info


def discover_public_contact(db: Session, prospect: OutreachProspect) -> OutreachProspect:
    """Inspect official company pages for publicly listed recruitment emails (never guess)."""
    candidate_urls = [
        u for u in [prospect.careers_url, prospect.website] if u
    ]

    found_email = None
    source_url = None
    fallback_careers = prospect.careers_url

    for url in candidate_urls:
        info = fetch_page_info(url)
        if not info.get("ok"):
            continue
        if not fallback_careers and info.get("careers_url"):
            fallback_careers = info["careers_url"]
        emails = info.get("emails") or []
        if emails:
            found_email = emails[0]
            source_url = url
            break
        # Also check contact_url if found on homepage
        contact_url = info.get("contact_url")
        if contact_url and contact_url not in candidate_urls:
            contact_info = fetch_page_info(contact_url)
            c_emails = contact_info.get("emails") or []
            if c_emails:
                found_email = c_emails[0]
                source_url = contact_url
                break

    if found_email:
        prospect.contact_email = found_email
        prospect.contact_role = "Public Recruitment / General Contact"
        prospect.contact_source_url = source_url
        prospect.contact_confidence = "public_webpage"
    else:
        prospect.careers_url = fallback_careers or prospect.website
        prospect.contact_source_url = prospect.careers_url
        prospect.contact_confidence = "careers_page_only"

    db.add(
        OutreachEvent(
            prospect_id=prospect.id,
            user_id=prospect.user_id,
            event_type="contact_discovery",
            event_details=(
                f"Found public email {found_email} at {source_url}"
                if found_email
                else f"No public email found; stored {prospect.careers_url}"
            ),
        )
    )
    db.commit()
    db.refresh(prospect)
    return prospect
