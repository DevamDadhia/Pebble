import os
from typing import Any, Dict, List
import httpx
from dotenv import load_dotenv

load_dotenv()

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


def search_tavily(query: str, max_results: int = 8) -> List[Dict[str, Any]]:
    """Query Tavily Search API and return normalized result dicts."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is missing in environment.")

    payload = {
        "api_key": api_key,
        "query": query,
        "search_depth": "basic",
        "max_results": max_results,
        "include_answer": False,
    }

    with httpx.Client(timeout=20.0) as client:
        resp = client.post(TAVILY_SEARCH_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()

    return data.get("results", []) or []
