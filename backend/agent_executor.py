"""
backend/agent_executor.py

Core agent execution engine for BeanLoop SaaS.

Responsibilities:
  - Load conversation history from DB (sliding window, ~80% of context)
  - Call master agent to classify intent and produce a Work Order
  - Route to the appropriate sub-agent (customer_support | marketing)
  - Emit SSE events per contracts/sse_events.py
  - Save user message + assistant response to DB
  - Log usage events (input_tokens + output_tokens)
  - Handle cancellation via asyncio.Event
  - Enforce Anthropic rate limits via asyncio.Semaphore
"""

import asyncio
import json
import logging
import os
import uuid
from collections.abc import AsyncGenerator

from backend.database import admin_client
from backend.streaming import format_sse_event, format_heartbeat

import agents.master as master_agent
import agents.customer_support as cs_agent
import agents.marketing as marketing_agent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Rate-limit semaphore (shared across all requests in this process)
# ---------------------------------------------------------------------------

_ANTHROPIC_SEMAPHORE = asyncio.Semaphore(5)  # Max 5 concurrent Anthropic calls

# ---------------------------------------------------------------------------
# Context window management
# ---------------------------------------------------------------------------

# claude-opus-4-6 context window is 200k tokens.
# We target ~80% = 160,000 tokens for history. Reserve 40,000 for response.
_MAX_HISTORY_TOKENS = 160_000

# Rough estimate: 1 token ≈ 4 chars. We use char count as a fast proxy.
_CHARS_PER_TOKEN = 4


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // _CHARS_PER_TOKEN)


def _sliding_window(messages: list[dict], max_tokens: int = _MAX_HISTORY_TOKENS) -> list[dict]:
    """
    Keep the most recent messages that fit within `max_tokens`.
    Always retains the system message (role="system") at index 0 if present.
    Trims from the oldest end.
    """
    if not messages:
        return []

    # Separate system messages (keep all) from conversation messages
    system_msgs = [m for m in messages if m.get("role") == "system"]
    convo_msgs = [m for m in messages if m.get("role") != "system"]

    system_token_estimate = sum(
        _estimate_tokens(m.get("content", "")) for m in system_msgs
    )
    budget = max_tokens - system_token_estimate

    # Walk from newest to oldest, accumulating until we exceed budget
    selected: list[dict] = []
    used = 0
    for msg in reversed(convo_msgs):
        cost = _estimate_tokens(msg.get("content", "") or "")
        if used + cost > budget:
            break
        selected.insert(0, msg)
        used += cost

    return system_msgs + selected


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def _load_history(session_id: str, user_id: str) -> list[dict]:
    """
    Load all messages for a session from Supabase, ordered by created_at.
    Returns them in Anthropic messages API format: [{role, content}, ...].
    App-level user_id filter + RLS provide defense in depth.
    """
    try:
        db = admin_client()
        resp = (
            db.table("messages")
            .select("role,content,tool_calls")
            .eq("session_id", session_id)
            .eq("user_id", user_id)
            .order("created_at", desc=False)
            .execute()
        )
        rows = resp.data or []
        history: list[dict] = []
        for row in rows:
            content = row["content"]
            # tool_calls stored as JSON in DB; reconstruct for Anthropic format
            tool_calls = row.get("tool_calls")
            if tool_calls:
                history.append({
                    "role": row["role"],
                    "content": content,
                    "tool_calls": tool_calls,
                })
            else:
                history.append({"role": row["role"], "content": content})
        return history
    except Exception as exc:
        logger.error("[agent_executor] Failed to load history: %s", exc)
        return []


async def _save_message(
    session_id: str,
    user_id: str,
    role: str,
    content: str,
    token_count: int = 0,
    tool_calls: dict | None = None,
) -> str:
    """Insert a single message row. Returns the new message ID."""
    msg_id = str(uuid.uuid4())
    try:
        db = admin_client()
        db.table("messages").insert({
            "id": msg_id,
            "session_id": session_id,
            "user_id": user_id,
            "role": role,
            "content": content,
            "token_count": token_count,
            "tool_calls": tool_calls,
        }).execute()
    except Exception as exc:
        logger.error("[agent_executor] Failed to save message: %s", exc)
    return msg_id


async def _log_usage(
    user_id: str,
    session_id: str,
    event_type: str,
    input_tokens: int,
    output_tokens: int,
) -> None:
    """Append a usage_events row (admin client — bypasses RLS)."""
    try:
        db = admin_client()
        db.table("usage_events").insert({
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "session_id": session_id,
            "event_type": event_type,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }).execute()
    except Exception as exc:
        logger.error("[agent_executor] Failed to log usage: %s", exc)


async def _update_session_status(session_id: str, status: str) -> None:
    """Update the agent_sessions.status field."""
    try:
        db = admin_client()
        db.table("agent_sessions").update({"status": status}).eq("id", session_id).execute()
    except Exception as exc:
        logger.error("[agent_executor] Failed to update session status: %s", exc)


# ---------------------------------------------------------------------------
# Credential helpers
# ---------------------------------------------------------------------------

def _get_tenant_credentials(user_id: str) -> dict:
    """
    Resolve tenant credentials.

    In Phase A all tenants share the same platform-level API keys read from
    env vars. In Phase C (BYOK) this will look up per-tenant encrypted keys.
    Returns a dict with keys: anthropic_api_key, asana_token,
    asana_support_project_gid, asana_marketing_project_gid, firecrawl_api_key.
    """
    return {
        "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY", ""),
        "asana_token": os.environ.get("ASANA_ACCESS_TOKEN", ""),
        "asana_support_project_gid": os.environ.get("ASANA_SUPPORT_PROJECT_GID", ""),
        "asana_marketing_project_gid": os.environ.get("ASANA_MARKETING_PROJECT_GID", ""),
        "firecrawl_api_key": os.environ.get("FIRECRAWL_API_KEY"),
    }


# ---------------------------------------------------------------------------
# Main execution engine
# ---------------------------------------------------------------------------

async def run_agent_stream(
    session_id: str,
    user_id: str,
    user_message: str,
    cancel_event: asyncio.Event,
) -> AsyncGenerator[str, None]:
    """
    Core streaming generator. Yields raw SSE-formatted strings.

    Flow:
      1. Emit status:thinking
      2. Load + window conversation history from DB
      3. Save user message to DB
      4. Acquire rate-limit semaphore
      5. Call master agent (classification)
      6. Emit status:routing
      7. Route to sub-agent
      8. Emit text_delta events for the final result
      9. Save assistant response to DB + log usage
     10. Emit done event
     11. Release semaphore

    Cancellation: checks cancel_event between major steps. In-flight HTTP
    calls (Asana, Firecrawl) complete naturally — we can't interrupt them.
    """
    total_input_tokens = 0
    total_output_tokens = 0
    partial_response = ""
    work_order: dict | None = None
    sub_result: dict | None = None

    # ------------------------------------------------------------------
    # 1. Emit initial status
    # ------------------------------------------------------------------
    yield format_sse_event("status", {"type": "thinking"})

    if cancel_event.is_set():
        yield format_sse_event("error", {"message": "Request cancelled", "code": "cancelled"})
        return

    # ------------------------------------------------------------------
    # 2. Load history (sliding window)
    # ------------------------------------------------------------------
    raw_history = await _load_history(session_id, user_id)
    history = _sliding_window(raw_history)
    logger.info(
        "[agent_executor] session=%s user=%s history_msgs=%d windowed=%d",
        session_id, user_id, len(raw_history), len(history),
    )

    # ------------------------------------------------------------------
    # 3. Save user message to DB
    # ------------------------------------------------------------------
    await _save_message(
        session_id=session_id,
        user_id=user_id,
        role="user",
        content=user_message,
        token_count=_estimate_tokens(user_message),
    )

    # ------------------------------------------------------------------
    # 4. Acquire rate-limit semaphore
    # ------------------------------------------------------------------
    async with _ANTHROPIC_SEMAPHORE:
        if cancel_event.is_set():
            yield format_sse_event("error", {"message": "Request cancelled", "code": "cancelled"})
            return

        creds = _get_tenant_credentials(user_id)

        # ------------------------------------------------------------------
        # 5. Call master agent (classification)
        # ------------------------------------------------------------------
        try:
            work_order = await master_agent.run(
                user_message=user_message,
                api_key=creds["anthropic_api_key"],
                conversation_history=history,
                user_id=user_id,
            )
            total_input_tokens += _estimate_tokens(user_message) + 200  # system prompt overhead
            total_output_tokens += _estimate_tokens(json.dumps(work_order))
        except Exception as exc:
            logger.error("[agent_executor] Master agent failed: %s", exc)
            yield format_sse_event("error", {
                "message": f"Classification failed: {exc}",
                "code": "master_error",
            })
            await _update_session_status(session_id, "error")
            return

        if cancel_event.is_set():
            yield format_sse_event("error", {"message": "Request cancelled", "code": "cancelled"})
            return

        # ------------------------------------------------------------------
        # 6. Emit routing event
        # ------------------------------------------------------------------
        target_agent = work_order.get("agent", "customer_support")
        yield format_sse_event("status", {"type": "routing"})
        yield format_sse_event("tool_call", {
            "tool": target_agent,
            "input": {
                "task_type": work_order.get("task_type", ""),
                "goal": work_order.get("goal", ""),
            },
        })

        # ------------------------------------------------------------------
        # 7. Route to sub-agent
        # ------------------------------------------------------------------
        try:
            yield format_sse_event("status", {"type": "tool_calling"})

            if target_agent == "customer_support":
                sub_result = await cs_agent.run(
                    work_order=work_order,
                    api_key=creds["anthropic_api_key"],
                    asana_token=creds["asana_token"],
                    asana_support_project_gid=creds["asana_support_project_gid"],
                    user_id=user_id,
                )
            elif target_agent == "marketing":
                sub_result = await marketing_agent.run(
                    work_order=work_order,
                    api_key=creds["anthropic_api_key"],
                    asana_token=creds["asana_token"],
                    asana_marketing_project_gid=creds["asana_marketing_project_gid"],
                    firecrawl_api_key=creds["firecrawl_api_key"],
                    user_id=user_id,
                )
            else:
                raise ValueError(f"Unknown agent: {target_agent!r}")

        except Exception as exc:
            logger.error("[agent_executor] Sub-agent '%s' failed: %s", target_agent, exc)
            yield format_sse_event("error", {
                "message": f"Agent execution failed: {exc}",
                "code": "agent_error",
            })
            await _update_session_status(session_id, "error")
            return

        # ------------------------------------------------------------------
        # 8. Emit tool_result + text_delta events
        # ------------------------------------------------------------------
        actions_summary = "; ".join(sub_result.get("actions_taken", [])[:3])
        yield format_sse_event("tool_result", {
            "tool": target_agent,
            "summary": actions_summary or "Agent completed.",
        })

        # Build the human-readable assistant response
        result_data = sub_result.get("result", {})
        result_summary = result_data.get("summary", sub_result.get("notes", ""))
        actions = sub_result.get("actions_taken", [])
        followups = sub_result.get("followups", [])

        response_lines: list[str] = []
        if result_summary:
            response_lines.append(result_summary)
        if actions:
            response_lines.append("\n**Actions taken:**")
            for action in actions:
                response_lines.append(f"- {action}")
        if followups:
            response_lines.append("\n**Follow-ups:**")
            for f in followups:
                response_lines.append(f"- {f}")

        assistant_response = "\n".join(response_lines).strip()
        if not assistant_response:
            assistant_response = json.dumps(result_data, indent=2)

        partial_response = assistant_response

        # Stream the response in chunks for a natural streaming feel
        chunk_size = 100
        for i in range(0, len(assistant_response), chunk_size):
            if cancel_event.is_set():
                break
            chunk = assistant_response[i:i + chunk_size]
            yield format_sse_event("text_delta", {"content": chunk})

        # Token estimates for sub-agent call
        total_input_tokens += _estimate_tokens(json.dumps(work_order)) + 500
        total_output_tokens += _estimate_tokens(assistant_response)

    # ------------------------------------------------------------------
    # 9. Save assistant response to DB + log usage
    # ------------------------------------------------------------------
    await _save_message(
        session_id=session_id,
        user_id=user_id,
        role="assistant",
        content=partial_response,
        token_count=total_output_tokens,
        tool_calls={
            "work_order": work_order,
            "sub_result_status": sub_result.get("status") if sub_result else None,
        } if work_order is not None else None,
    )

    await _log_usage(
        user_id=user_id,
        session_id=session_id,
        event_type="llm_call",
        input_tokens=total_input_tokens,
        output_tokens=total_output_tokens,
    )

    await _update_session_status(session_id, "completed")

    # ------------------------------------------------------------------
    # 10. Emit done event
    # ------------------------------------------------------------------
    yield format_sse_event("done", {
        "tokens_used": total_input_tokens + total_output_tokens,
        "session_id": session_id,
    })
