"""
agents/master.py

Master agent for BeanLoop.
Responsibilities:
  - Receive the user message.
  - Classify intent as "customer_support" or "marketing".
  - Produce a structured Work Order (dict) for the appropriate sub-agent.

Uses the Claude Agent SDK (OAuth auth via claude CLI).
No API keys required — authentication is managed by `claude auth login`.
"""

import json
import re
import uuid
import anyio

from claude_agent_sdk import (
    query,
    ClaudeAgentOptions,
    ResultMessage,
    CLINotFoundError,
    CLIConnectionError,
)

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

    # Strip markdown code fences if the agent wrapped the JSON
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(
            line for line in lines
            if not line.strip().startswith("```")
        ).strip()

    # Try direct parse first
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

async def run(user_message: str) -> dict:
    """
    Classify user intent and return a Work Order dict.

    Raises:
        CLINotFoundError    if the claude CLI is not installed.
        CLIConnectionError  if the Claude session cannot be established.
        ValueError          if the agent returns unparseable output.
    """
    result_text: str | None = None

    async for message in query(
        prompt=user_message,
        options=ClaudeAgentOptions(
            system_prompt=_SYSTEM_PROMPT,
            allowed_tools=[],   # Classification needs no tools
            max_turns=3,
        ),
    ):
        if isinstance(message, ResultMessage):
            result_text = message.result

    if not result_text:
        raise ValueError("Master agent returned an empty result.")

    work_order = _parse_work_order(result_text)

    # Ensure work_id is always present
    if not work_order.get("work_id"):
        work_order["work_id"] = str(uuid.uuid4())

    return work_order
