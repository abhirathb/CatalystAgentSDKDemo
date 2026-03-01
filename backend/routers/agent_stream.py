"""
backend/routers/agent_stream.py

POST /api/agent/stream — SSE endpoint that executes the agent pipeline
and streams events back to the client.

Contract: contracts/sse_events.py
Events: status, text_delta, tool_call, tool_result, error, done

Cancellation:
  - Client aborts fetch → server detects via request.is_disconnected()
  - asyncio.Event set → agent coroutine stops after current step
  - Partial response saved to DB by agent_executor
  - In-progress tool calls complete naturally (can't interrupt HTTP)

Rate limiting:
  - asyncio.Semaphore in agent_executor limits concurrent Anthropic calls
"""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from backend.auth import get_current_user
from backend.agent_executor import run_agent_stream
from backend.models import SendMessageRequest
from backend.streaming import SSE_HEADERS, disconnect_poller

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/agent", tags=["agent"])


async def _stream_with_heartbeat(
    session_id: str,
    user_id: str,
    user_message: str,
    request: Request,
) -> None:
    """
    Inner generator that merges:
      1. Agent event stream (format_sse_event strings)
      2. Heartbeat pings (every 15s, via a background task)
      3. Disconnect detection (polling request.is_disconnected())
    """
    cancel_event = asyncio.Event()

    # Start disconnect poller as a background task
    poller_task = asyncio.create_task(
        disconnect_poller(request, cancel_event, poll_interval=1.0)
    )

    try:
        async for sse_chunk in run_agent_stream(
            session_id=session_id,
            user_id=user_id,
            user_message=user_message,
            cancel_event=cancel_event,
        ):
            if cancel_event.is_set():
                logger.info(
                    "[agent_stream] Cancelled mid-stream session=%s user=%s",
                    session_id, user_id,
                )
                break
            yield sse_chunk

    except asyncio.CancelledError:
        logger.info("[agent_stream] Task cancelled session=%s", session_id)
    except Exception as exc:
        logger.error("[agent_stream] Unhandled error session=%s: %s", session_id, exc)
        from backend.streaming import format_sse_event
        yield format_sse_event("error", {
            "message": "Internal server error",
            "code": "internal_error",
        })
    finally:
        cancel_event.set()
        poller_task.cancel()
        try:
            await poller_task
        except asyncio.CancelledError:
            pass


@router.post("/stream")
async def agent_stream(
    request: Request,
    body: SendMessageRequest,
    current_user: dict = Depends(get_current_user),
) -> StreamingResponse:
    """
    POST /api/agent/stream

    Accepts a JSON body: {"content": str, "session_id": str}
    Returns a text/event-stream SSE response.

    The client should use fetch() + ReadableStream (not EventSource)
    since this is a POST endpoint with a request body.
    """
    user_id: str = current_user["id"]
    session_id: str = body.session_id
    user_message: str = body.content.strip()

    if not user_message:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Message content cannot be empty.",
        )

    # Validate session belongs to this user
    from backend.database import admin_client
    try:
        db = admin_client()
        session_resp = (
            db.table("agent_sessions")
            .select("id,status,user_id")
            .eq("id", session_id)
            .eq("user_id", user_id)
            .maybe_single()
            .execute()
        )
        if not session_resp.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found.",
            )
        if session_resp.data.get("status") == "cancelled":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Session is cancelled.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[agent_stream] Session validation error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to validate session.",
        ) from exc

    logger.info(
        "[agent_stream] Starting stream session=%s user=%s",
        session_id, user_id,
    )

    return StreamingResponse(
        _stream_with_heartbeat(
            session_id=session_id,
            user_id=user_id,
            user_message=user_message,
            request=request,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
