"""
backend/streaming.py

SSE streaming utilities for the BeanLoop agent API.

Provides:
  - format_sse_event: serialize an SSE event with monotonic ID
  - heartbeat_generator: yield keep-alive comments every 15s
  - SSE_HEADERS: response headers required for SSE (no buffering)
  - DisconnectError: raised when client disconnects mid-stream
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Headers
# ---------------------------------------------------------------------------

SSE_HEADERS = {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # Disable nginx/proxy buffering
}

# ---------------------------------------------------------------------------
# Event formatting
# ---------------------------------------------------------------------------

_event_counter: int = 0


def _next_id() -> int:
    """Return a process-scoped monotonically increasing event ID."""
    global _event_counter
    _event_counter += 1
    return _event_counter


def format_sse_event(event_name: str, data: dict, event_id: int | None = None) -> str:
    """
    Format a single SSE message.

    Output format:
        id: <monotonic_int>
        event: <event_name>
        data: <json_payload>
        (blank line)

    Args:
        event_name:  One of the event names from contracts/sse_events.py.
        data:        Payload dict — will be JSON-serialised.
        event_id:    If None, auto-assigns a monotonically increasing ID.

    Returns:
        Formatted SSE string ready to be yielded in an EventSourceResponse.
    """
    eid = event_id if event_id is not None else _next_id()
    payload = json.dumps(data, ensure_ascii=False)
    return f"id: {eid}\nevent: {event_name}\ndata: {payload}\n\n"


def format_heartbeat() -> str:
    """Return an SSE comment (keep-alive ping) that won't be parsed as an event."""
    return f": heartbeat {int(time.time())}\n\n"


# ---------------------------------------------------------------------------
# Heartbeat generator
# ---------------------------------------------------------------------------

async def heartbeat_generator(
    interval: float = 15.0,
    cancel_event: asyncio.Event | None = None,
) -> AsyncGenerator[str, None]:
    """
    Yield SSE heartbeat comments every `interval` seconds.

    Stops when `cancel_event` is set or the generator is closed.
    Intended to be merged with the main event stream.
    """
    while True:
        if cancel_event and cancel_event.is_set():
            return
        yield format_heartbeat()
        try:
            if cancel_event:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.ensure_future(cancel_event.wait())),
                    timeout=interval,
                )
                return
            else:
                await asyncio.sleep(interval)
        except asyncio.TimeoutError:
            pass  # Interval elapsed — send next heartbeat


# ---------------------------------------------------------------------------
# Disconnect detection
# ---------------------------------------------------------------------------

class DisconnectError(Exception):
    """Raised when the SSE client disconnects before the stream completes."""


async def check_disconnect(request) -> bool:
    """
    Non-blocking check: returns True if the HTTP client has disconnected.
    Uses Starlette's request.is_disconnected() coroutine.
    """
    try:
        return await request.is_disconnected()
    except Exception:
        return False


async def disconnect_poller(
    request,
    cancel_event: asyncio.Event,
    poll_interval: float = 1.0,
) -> None:
    """
    Background task: polls request.is_disconnected() every `poll_interval` seconds.
    Sets `cancel_event` as soon as the client drops the connection.

    Usage:
        cancel_event = asyncio.Event()
        asyncio.create_task(disconnect_poller(request, cancel_event))
    """
    while not cancel_event.is_set():
        try:
            if await request.is_disconnected():
                logger.info("[streaming] Client disconnected — setting cancel_event")
                cancel_event.set()
                return
        except Exception as exc:
            logger.debug("[streaming] disconnect_poller error: %s", exc)
            cancel_event.set()
            return
        await asyncio.sleep(poll_interval)
