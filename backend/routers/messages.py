"""
Message list endpoint.

GET /api/sessions/{id}/messages → list[Message]

Supports optional pagination via ?limit=&before= query params.
Returns messages in chronological order (oldest first) for correct chat rendering.

Defense in depth:
- Bearer JWT validated by get_current_user dependency
- Session ownership verified before returning messages
- DB query includes user_id filter in addition to RLS
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from backend.auth import get_current_user
from backend.database import user_client
from backend.models import Message

logger = logging.getLogger(__name__)

router = APIRouter()


def _extract_jwt(request: Request) -> str:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[len("Bearer "):]
    return ""


@router.get("/{session_id}/messages", response_model=list[Message])
async def list_messages(
    session_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
    limit: int = Query(default=100, ge=1, le=500),
    before: str | None = Query(default=None, description="Cursor: return messages created before this ISO timestamp"),
):
    """
    Return messages for a session in chronological order.
    Verifies the session belongs to the authenticated user before returning data.
    """
    user_id = current_user["id"]
    jwt = _extract_jwt(request)

    db = user_client(jwt)

    # Verify the session belongs to this user (app-level check + RLS)
    session_check = (
        db.table("agent_sessions")
        .select("id")
        .eq("id", session_id)
        .eq("user_id", user_id)
        .execute()
    )
    if not session_check.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    # Fetch messages — always filter by user_id for defense in depth
    query = (
        db.table("messages")
        .select("id, session_id, role, content, tool_calls, token_count, created_at")
        .eq("session_id", session_id)
        .eq("user_id", user_id)
        .order("created_at", desc=False)
        .limit(limit)
    )

    if before:
        query = query.lt("created_at", before)

    result = query.execute()

    return [
        Message(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            tool_calls=row.get("tool_calls"),
            token_count=row.get("token_count", 0),
            created_at=row["created_at"],
        )
        for row in (result.data or [])
    ]
