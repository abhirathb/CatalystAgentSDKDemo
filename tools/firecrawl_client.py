"""
tools/firecrawl_client.py

Async Firecrawl v1 search wrapper using httpx.
All auth tokens are passed as parameters per-request (multi-tenant safe).
No secrets read from environment variables.
"""

import logging

import httpx

_BASE = "https://api.firecrawl.dev/v1"

logger = logging.getLogger(__name__)


async def search(query: str, api_key: str, limit: int = 5) -> list[dict]:
    """
    Search the web via Firecrawl and return up to `limit` results.

    Each result is a dict with keys: url, title, description, markdown.
    Returns an empty list on non-fatal errors (e.g., quota exceeded).
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{_BASE}/search",
                headers=headers,
                json={"query": query, "limit": limit},
            )
            resp.raise_for_status()
            return resp.json().get("data", [])
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("[firecrawl_client] HTTP %s from Firecrawl: %s", status, exc)
        return []
    except httpx.RequestError as exc:
        logger.warning("[firecrawl_client] Request error: %s", exc)
        return []
