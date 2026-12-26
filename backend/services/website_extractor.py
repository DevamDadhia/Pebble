import re
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
RECRUITING_EMAIL_PREFIXES = ("careers", "jobs", "hr", "talent", "recruit", "hiring", "intern", "people", "hello", "contact")
BLOCKED_DOMAINS = ("linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "glassdoor.com", "indeed.com", "naukri.com")


def normalize_domain(url: str) -> str:
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{parsed.scheme or 'https'}://{host}" if host else ""


def is_blocked_domain(url: str) -> bool:
    host = urlparse(url).netloc.lower()
    return any(b in host for b in BLOCKED_DOMAINS)


def fetch_page_info(url: str, timeout: float = 10.0) -> Dict[str, object]:
    """Fetch a public webpage and extract title, description, careers/contact links, and public emails."""
    headers = {"User-Agent": "PebbleAI-OutreachBot/1.0 (respectful-public-reader)"}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or "text/html" not in resp.headers.get("content-type", ""):
                return {"ok": False, "emails": [], "careers_url": None, "contact_url": None, "title": "", "description": ""}
            html = resp.text
    except Exception:
        return {"ok": False, "emails": [], "careers_url": None, "contact_url": None, "title": "", "description": ""}

    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_desc = ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag and meta_tag.get("content"):
        meta_desc = meta_tag["content"].strip()

    careers_url: Optional[str] = None
    contact_url: Optional[str] = None
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = (a.get_text() or "").strip().lower()
        href_lower = href.lower()
        full_url = urljoin(url, href)
        if not careers_url and any(k in href_lower or k in text for k in ("career", "intern", "jobs", "join-us", "hiring")):
            careers_url = full_url
        if not contact_url and any(k in href_lower or k in text for k in ("contact", "about")):
            contact_url = full_url

    raw_text = soup.get_text(" ", strip=True)
    emails: List[str] = []
    for match in EMAIL_REGEX.findall(raw_text):
        lower = match.lower()
        if not lower.endswith((".png", ".jpg", ".jpeg", ".svg", ".webp")) and lower not in emails:
            emails.append(lower)

    # Prioritize recruiting-related emails
    emails.sort(key=lambda e: 0 if any(e.startswith(p) for p in RECRUITING_EMAIL_PREFIXES) else 1)

    return {
        "ok": True,
        "title": title,
        "description": meta_desc,
        "careers_url": careers_url,
        "contact_url": contact_url,
        "emails": emails,
    }
