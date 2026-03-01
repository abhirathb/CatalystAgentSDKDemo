"""
Session CRUD endpoints.

POST   /api/sessions         → CreateSessionResponse
GET    /api/sessions         → list[SessionSummary]
GET    /api/sessions/{id}    → SessionDetail
DELETE /api/sessions/{id}    → 204 No Content  (sets status = 'cancelled')

Defense in depth:
- Bearer JWT validated by get_current_user dependency
- All DB queries include .eq("user_id", user_id) app-level filter
- Supabase RLS also enforces auth.uid() = user_id
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response

from backend.auth import get_current_user
from backend.database import user_client
from backend.models import CreateSessionRequest, CreateSessionResponse, SessionDetail, SessionSummary

logger = logging.getLogger(__name__)

router = APIRouter()


def _extract_jwt(request: Request) -> str:
    """Pull the raw Bearer token from the Authorization header."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[len("Bearer "):]
    return ""


@router.post("", response_model=CreateSessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    body: CreateSessionRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Create a new agent session for the authenticated user."""
    user_id = current_user["id"]
    jwt = _extract_jwt(request)
    title = body.title or "New Session"

    db = user_client(jwt)
    result = (
        db.table("agent_sessions")
        .insert({"user_id": user_id, "title": title, "status": "active"})
        .execute()
    )

    if not result.data:
        logger.error("Failed to create session for user %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create session",
        )

    row = result.data[0]
    return CreateSessionResponse(
        id=row["id"],
        title=row["title"],
        status=row["status"],
        created_at=row["created_at"],
    )


@router.get("", response_model=list[SessionSummary])
async def list_sessions(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Return all sessions for the authenticated user, newest first."""
    user_id = current_user["id"]
    jwt = _extract_jwt(request)

    db = user_client(jwt)
    result = (
        db.table("agent_sessions")
        .select("id, title, status, created_at, updated_at")
        .eq("user_id", user_id)
        .order("updated_at", desc=True)
        .execute()
    )

    return [
        SessionSummary(
            id=row["id"],
            title=row["title"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        for row in (result.data or [])
    ]


@router.get("/{session_id}", response_model=SessionDetail)
async def get_session(
    session_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """Return a single session by ID. Returns 404 if not found or not owned by user."""
    user_id = current_user["id"]
    jwt = _extract_jwt(request)

    db = user_client(jwt)
    result = (
        db.table("agent_sessions")
        .select("id, title, status, created_at, updated_at")
        .eq("id", session_id)
        .eq("user_id", user_id)  # app-level ownership check
        .single()
        .execute()
    )

    if not result.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    row = result.data
    return SessionDetail(
        id=row["id"],
        title=row["title"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    """
    Soft-delete a session by setting status = 'cancelled'.
    Returns 404 if the session doesn't exist or is not owned by the user.
    """
    user_id = current_user["id"]
    jwt = _extract_jwt(request)

    db = user_client(jwt)

    # Verify ownership before updating
    check = (
        db.table("agent_sessions")
        .select("id")
        .eq("id", session_id)
        .eq("user_id", user_id)
        .execute()
    )
    if not check.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

    db.table("agent_sessions").update({"status": "cancelled"}).eq("id", session_id).execute()

    return Response(status_code=status.HTTP_204_NO_CONTENT)
