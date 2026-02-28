"""
tools/firecrawl_client.py

Thin Firecrawl v1 search wrapper.
All configuration read from environment variables — no secrets hardcoded.

Required env var:
  FIRECRAWL_API_KEY   API key from app.firecrawl.dev
"""

import os
import requests

_BASE = "https://api.firecrawl.dev/v1"


def _headers() -> dict:
    key = os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        raise RuntimeError("FIRECRAWL_API_KEY env var is not set.")
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def search(query: str, limit: int = 5) -> list[dict]:
    """
    Search the web via Firecrawl and return up to `limit` results.

    Each result is a dict with keys: url, title, description, markdown.
    Returns an empty list on non-fatal errors (e.g., quota exceeded).
    """
    try:
        resp = requests.post(
            f"{_BASE}/search",
            headers=_headers(),
            json={"query": query, "limit": limit},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("data", [])
    except requests.HTTPError as exc:
        # Non-fatal: log and return empty so the agent can still generate ideas
        status = exc.response.status_code if exc.response is not None else "?"
        print(f"[firecrawl_client] HTTP {status} from Firecrawl: {exc}")
        return []
    except requests.RequestException as exc:
        print(f"[firecrawl_client] Request error: {exc}")
        return []
