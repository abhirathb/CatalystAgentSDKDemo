"""
agents/customer_support.py

CustomerSupportAgent for BeanLoop.

Workflow (per /playbooks/customer_support/sop.md):
  1. Fetch all open tickets from "Support – Inbox" Asana project.
  2. Group by section (section = status).
  3. Sort "New" tickets oldest-first; take up to 2.
  4. For each ticket — via Anthropic Messages API:
       a. Categorize  (Billing | Subscription | Shipping | Quality)
       b. Assign severity  (Low | Medium | High)
       c. Draft a response
  5. Post draft as an Asana comment.
  6. Move ticket to "In Progress" section.
  7. Log to ledger/customer_support/responses.jsonl.

Uses the Anthropic Python SDK with injected credentials (multi-tenant safe).
Uses tools/asana_client.py for all Asana operations (async httpx).
"""

import json
import logging
import re

import anthropic

from tools.asana_client import (
    get_project_tasks,
    get_sections,
    group_tasks_by_section,
    add_comment,
    move_task_to_section,
)
from tools.logger import append_ledger_record

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Model config
# ---------------------------------------------------------------------------

_MODEL = "claude-opus-4-6"

# ---------------------------------------------------------------------------
# Tool definitions for Anthropic tool-use loop
# ---------------------------------------------------------------------------

_TOOLS: list[dict] = [
    {
        "name": "assess_ticket",
        "description": (
            "Categorize a support ticket and draft a response. "
            "Returns category, severity, severity_reason, and draft_response."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticket_title": {
                    "type": "string",
                    "description": "The title/name of the support ticket.",
                },
                "ticket_notes": {
                    "type": "string",
                    "description": "The body/notes of the support ticket.",
                },
            },
            "required": ["ticket_title", "ticket_notes"],
        },
    }
]

# ---------------------------------------------------------------------------
# AI assessment — one Claude call per ticket
# ---------------------------------------------------------------------------

_ASSESS_SYSTEM_PROMPT = """\
You are a customer support classifier for BeanLoop, a specialty coffee subscription service.

Given a support ticket title and notes, return ONLY a JSON object — no prose, no fences:

{
  "category": "Billing" | "Subscription" | "Shipping" | "Quality",
  "severity": "Low" | "Medium" | "High",
  "severity_reason": "<one sentence explaining the severity>",
  "draft_response": "<professional, empathetic 3–5 sentence reply to the customer>"
}

Category definitions:
  Billing      — payment failures, incorrect charges, refund requests
  Subscription — plan changes, pauses, cancellations, renewals
  Shipping     — late/lost delivery, wrong address, damaged in transit
  Quality      — bad beans, wrong roast, damaged packaging

Severity rules:
  High   — customer threatening churn, order >$100, safety concern
  Medium — delay or partial issue, moderate frustration expressed
  Low    — general inquiry, minor inconvenience, informational
"""


def _parse_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = "\n".join(
            line for line in text.splitlines()
            if not line.strip().startswith("```")
        ).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]+\}", text)
        if match:
            return json.loads(match.group())
        raise ValueError(f"Cannot parse JSON from: {raw!r}")


async def _assess_ticket(name: str, notes: str, client: anthropic.AsyncAnthropic) -> dict:
    """
    Call Claude via Anthropic Messages API (tool-use loop) to categorize
    and draft a response for a single ticket.
    """
    messages: list[dict] = [
        {
            "role": "user",
            "content": f"Ticket title: {name}\n\nNotes:\n{notes or '(no notes provided)'}",
        }
    ]

    # Tool-use loop: send → check tool_use → execute → send tool_result → repeat
    while True:
        response = await client.messages.create(
            model=_MODEL,
            max_tokens=1024,
            system=_ASSESS_SYSTEM_PROMPT,
            messages=messages,
            tools=_TOOLS,
        )

        # Append assistant turn
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            # Extract text result
            result_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    result_text += block.text
            if not result_text.strip():
                raise ValueError(f"No assessment returned for ticket: {name!r}")
            return _parse_json(result_text)

        elif response.stop_reason == "tool_use":
            # Execute each tool call and collect results
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                tool_input = block.input
                if block.name == "assess_ticket":
                    # This is a self-referential tool — the model wants us to
                    # provide the assessment. We return the raw ticket info back
                    # so the model can generate the structured response.
                    tool_result_content = json.dumps({
                        "ticket_title": tool_input.get("ticket_title", name),
                        "ticket_notes": tool_input.get("ticket_notes", notes),
                        "instruction": "Now generate the assessment JSON.",
                    })
                else:
                    tool_result_content = json.dumps({"error": f"Unknown tool: {block.name}"})

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": tool_result_content,
                })

            messages.append({"role": "user", "content": tool_results})

        else:
            # max_tokens or other stop — collect whatever text we have
            result_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    result_text += block.text
            if result_text.strip():
                return _parse_json(result_text)
            raise ValueError(f"Unexpected stop_reason '{response.stop_reason}' for ticket: {name!r}")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

async def run(
    work_order: dict,
    api_key: str,
    asana_token: str,
    asana_support_project_gid: str,
    user_id: str | None = None,
) -> dict:
    """
    Execute the CustomerSupportAgent workflow.

    Args:
        work_order:                 Work Order dict from master agent.
        api_key:                    Anthropic API key for this tenant.
        asana_token:                Asana Personal Access Token for this tenant.
        asana_support_project_gid:  GID of the "Support – Inbox" Asana project.
        user_id:                    Tenant user ID for logging (optional).

    Returns:
        Sub-agent response dict matching the Work Order response schema.
    """
    client = anthropic.AsyncAnthropic(api_key=api_key)
    actions_taken: list[str] = []
    tickets_processed: list[dict] = []
    needs_human_review = False

    # ------------------------------------------------------------------
    # 1. Fetch tasks & group by section
    # ------------------------------------------------------------------
    sections = await get_sections(asana_support_project_gid, asana_token)
    section_map: dict[str, str] = {s["name"]: s["gid"] for s in sections}

    all_tasks = await get_project_tasks(asana_support_project_gid, asana_token)
    tasks_by_section = group_tasks_by_section(all_tasks)

    status_counts: dict[str, int] = {
        name: len(tasks) for name, tasks in tasks_by_section.items()
    }
    actions_taken.append(f"Fetched {len(all_tasks)} open tickets. Status breakdown: {status_counts}")

    # ------------------------------------------------------------------
    # 2. Find "New" section (case-insensitive)
    # ------------------------------------------------------------------
    new_section_name: str | None = next(
        (name for name in tasks_by_section if "new" in name.lower()), None
    )
    new_tasks = sorted(
        tasks_by_section.get(new_section_name, []),
        key=lambda t: t.get("created_at", ""),
    ) if new_section_name else []

    if not new_tasks:
        actions_taken.append("No 'New' tickets found — nothing to process.")

    # ------------------------------------------------------------------
    # 3. Resolve "In Progress" section GID for status update
    # ------------------------------------------------------------------
    in_progress_gid: str | None = next(
        (
            gid for name, gid in section_map.items()
            if "in progress" in name.lower() or "in-progress" in name.lower()
        ),
        None,
    )

    # ------------------------------------------------------------------
    # 4. Process up to 2 oldest "New" tickets
    # ------------------------------------------------------------------
    for ticket in new_tasks[:2]:
        task_gid: str = ticket["gid"]
        task_name: str = ticket.get("name", "")
        task_notes: str = ticket.get("notes", "")

        try:
            assessment = await _assess_ticket(task_name, task_notes, client)
        except Exception as exc:
            logger.warning("[customer_support] Assessment failed for '%s': %s", task_name, exc)
            actions_taken.append(f"Assessment failed for '{task_name}': {exc}. Skipping.")
            needs_human_review = True
            continue

        category = assessment.get("category", "Quality")
        severity = assessment.get("severity", "Low")
        draft = assessment.get("draft_response", "")
        reason = assessment.get("severity_reason", "")

        # Post draft response as Asana comment
        comment = (
            f"[Draft Response — {category} | Severity: {severity}]\n\n"
            f"{draft}\n\n"
            f"Severity reason: {reason}"
        )
        await add_comment(task_gid, comment, asana_token)

        # Move to "In Progress"
        if in_progress_gid:
            await move_task_to_section(task_gid, in_progress_gid, asana_token)

        if severity == "High":
            needs_human_review = True

        tickets_processed.append({
            "task_gid": task_gid,
            "name": task_name,
            "category": category,
            "severity": severity,
            "draft_added": True,
            "moved_to_in_progress": in_progress_gid is not None,
        })
        actions_taken.append(
            f"Ticket '{task_name}' → category={category}, severity={severity}. "
            "Draft comment posted."
            + (" Status → In Progress." if in_progress_gid else "")
        )

    # ------------------------------------------------------------------
    # 5. Log to ledger
    # ------------------------------------------------------------------
    summary = (
        f"Processed {len(tickets_processed)} of {min(2, len(new_tasks))} "
        f"New tickets. Status counts: {status_counts}."
    )
    record_id = append_ledger_record(
        "ledger/customer_support/responses.jsonl",
        {
            "agent": "customer_support",
            "task_type": work_order.get("task_type", "process_support_inbox"),
            "work_id": work_order["work_id"],
            "user_id": user_id,
            "status": "needs_review" if needs_human_review else "success",
            "status_counts": status_counts,
            "tickets_processed": [
                {"task_gid": t["task_gid"], "category": t["category"],
                 "severity": t["severity"]}
                for t in tickets_processed
            ],
            "summary": summary,
        },
    )

    # ------------------------------------------------------------------
    # 6. Return sub-agent response
    # ------------------------------------------------------------------
    return {
        "work_id": work_order["work_id"],
        "status": "needs_review" if needs_human_review else "success",
        "actions_taken": actions_taken,
        "result": {
            "status_counts": status_counts,
            "tickets_processed": tickets_processed,
            "summary": summary,
        },
        "citations": [
            {
                "source_file": "playbooks/customer_support/sop.md",
                "snippet": "Process up to 2 oldest New tickets; categorize and assign severity.",
            }
        ],
        "notes": (
            f"Ledger record: {record_id}. "
            + ("Human review required (High severity or assessment error)."
               if needs_human_review else "")
        ),
        "followups": (
            ["Review high-severity ticket(s) and confirm draft responses."]
            if needs_human_review else []
        ),
    }
