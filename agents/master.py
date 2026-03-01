"""
agents/master.py

Master agent for BeanLoop.
Responsibilities:
  - Receive the user message + conversation history.
  - Classify intent as "customer_support" or "marketing".
  - Produce a structured Work Order (dict) for the appropriate sub-agent.

Uses the Anthropic Python SDK with per-request API keys (multi-tenant safe).
"""

import json
import logging
import re
import uuid

import anthropic

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Model config
# ---------------------------------------------------------------------------

_MODEL = "claude-opus-4-6"

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You are the Master agent for BeanLoop, a specialty coffee subscription service.

Your ONLY job is to classify the user's request and return a Work Order JSON.

## Classification rules
- "customer_support"  →  support inbox, tickets, customer issues, complaints,
                         billing questions, refunds, shipping problems
- "marketing"         →  content calendar, social media posts, scheduled content,
                         drafts, captions, CTAs, Firecrawl, content ideas

## Output
Return ONLY a single JSON object — no prose, no markdown fences:

{
  "work_id": "<uuid4>",
  "agent": "customer_support" | "marketing",
  "task_type": "process_support_inbox" | "process_content_calendar",
  "goal": "<one-sentence goal>",
  "context": {},
  "constraints": ["Consult /playbooks/shared.md before acting"],
  "allowed_tools": ["asana_read", "asana_write", "firecrawl_search"],
  "required_outputs": {
    "summary": "string",
    "actions_taken": "array of strings"
  },
  "risk_level": "low",
  "needs_human_review": false
}

If the intent is ambiguous, default to "customer_support".
"""

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_work_order(raw: str) -> dict:
    """Extract and parse the JSON work order from the agent's result string."""
    text = raw.strip()

    # Strip markdown code fences if the model wrapped the JSON
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines
            if not line.strip().startswith("```")
        ).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Fallback: extract the first {...} block
    match = re.search(r"\{[\s\S]+\}", text)
    if match:
        return json.loads(match.group())

    raise ValueError(f"Could not parse Work Order JSON from master result:\n{raw!r}")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

async def run(
    user_message: str,
    api_key: str,
    conversation_history: list[dict] | None = None,
    user_id: str | None = None,
) -> dict:
    """
    Classify user intent and return a Work Order dict.

    Args:
        user_message:          The user's raw input text.
        api_key:               Anthropic API key for this tenant.
        conversation_history:  Prior messages in Anthropic format (optional).
        user_id:               Tenant user ID for logging (optional).

    Returns:
        Work Order dict with at minimum: work_id, agent, task_type, goal.

    Raises:
        ValueError: if the model returns unparseable output.
        anthropic.APIError: on API-level failures.
    """
    client = anthropic.AsyncAnthropic(api_key=api_key)

    # Classification needs no tools — pure text classification
    # The master agent does not use the conversation history for routing;
    # it only looks at the latest user message to classify intent.
    messages: list[dict] = [{"role": "user", "content": user_message}]

    response = await client.messages.create(
        model=_MODEL,
        max_tokens=512,
        system=_SYSTEM_PROMPT,
        messages=messages,
    )

    result_text = ""
    for block in response.content:
        if block.type == "text":
            result_text += block.text

    if not result_text.strip():
        raise ValueError("Master agent returned an empty result.")

    work_order = _parse_work_order(result_text)

    # Ensure work_id is always present
    if not work_order.get("work_id"):
        work_order["work_id"] = str(uuid.uuid4())

    logger.info(
        "[master] user_id=%s work_id=%s agent=%s",
        user_id,
        work_order.get("work_id"),
        work_order.get("agent"),
    )

    return work_order
