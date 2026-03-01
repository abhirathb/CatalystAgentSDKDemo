"""
agents/marketing.py

MarketingAgent for BeanLoop.

Workflow (per /playbooks/marketing/sop.md):
  1. Fetch all open tasks from "Marketing – Content Calendar" Asana project.
  2. Filter to this week (Mon–Sun by due_on).
  3. Group by section; count "Scheduled" tasks.
  4. If Scheduled < 3:
       a. Search for coffee inspiration via Firecrawl.
       b. Generate 3 content ideas (title, caption, CTA) via Anthropic Messages API.
       c. Create Draft tasks in Asana (idempotency: skip if name already exists).
  5. Log to ledger/marketing/responses.jsonl.

Uses the Anthropic Python SDK with injected credentials (multi-tenant safe).
Uses tools/asana_client.py and tools/firecrawl_client.py (async httpx).
"""

import json
import logging
import re
from datetime import date, timedelta

import anthropic

from tools.asana_client import (
    get_project_tasks,
    get_sections,
    group_tasks_by_section,
    create_task,
)
from tools.firecrawl_client import search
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
        "name": "generate_content_ideas",
        "description": (
            "Generate exactly 3 coffee-related social media content ideas "
            "based on the provided inspiration context. Each idea includes "
            "title, caption, cta, and content_type."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "inspiration_context": {
                    "type": "string",
                    "description": "Recent coffee content from the web or general topic guidance.",
                },
            },
            "required": ["inspiration_context"],
        },
    }
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _this_week_range() -> tuple[str, str]:
    """Return (monday_iso, sunday_iso) for the current calendar week."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


def _parse_json_array(raw: str) -> list[dict]:
    text = raw.strip()
    if text.startswith("```"):
        text = "\n".join(
            line for line in text.splitlines()
            if not line.strip().startswith("```")
        ).strip()
    try:
        result = json.loads(text)
        return result if isinstance(result, list) else [result]
    except json.JSONDecodeError:
        pass
    match = re.search(r"\[[\s\S]+\]", text)
    if match:
        return json.loads(match.group())
    raise ValueError(f"Cannot parse JSON array from: {raw!r}")


# ---------------------------------------------------------------------------
# AI content generation — one Claude call with tool-use loop
# ---------------------------------------------------------------------------

_CONTENT_SYSTEM_PROMPT = """\
You are a social media content strategist for BeanLoop, a specialty coffee subscription service.

Generate exactly 3 original content ideas for Instagram / LinkedIn based on the inspiration provided.

Return ONLY a JSON array — no prose, no fences:

[
  {
    "title": "<short post title, max 10 words>",
    "caption": "<2–4 sentence caption with 3–5 relevant hashtags>",
    "cta": "<call-to-action phrase, e.g. 'Shop our subscription', 'Try it free'>",
    "content_type": "educational" | "promotional" | "inspirational"
  },
  ...
]

Rules:
  - Vary content_type across the 3 ideas.
  - Keep captions authentic, conversational, and on-brand for specialty coffee.
  - Include at least one post referencing BeanLoop's subscription offering.
"""


async def _generate_ideas(
    firecrawl_results: list[dict],
    client: anthropic.AsyncAnthropic,
) -> list[dict]:
    """Call Claude via Anthropic Messages API (tool-use loop) to generate content ideas."""
    if firecrawl_results:
        context_lines = [
            f"- {r.get('title', 'Untitled')} | {r.get('url', '')} — {r.get('description', '')}"
            for r in firecrawl_results[:5]
        ]
        context = "Recent coffee content from the web:\n" + "\n".join(context_lines)
    else:
        context = (
            "No external sources available. "
            "Generate ideas based on specialty coffee trends (e.g. single origin, cold brew, "
            "sustainability, home brewing techniques)."
        )

    messages: list[dict] = [{"role": "user", "content": context}]

    # Tool-use loop: send → check tool_use → execute → send tool_result → repeat
    while True:
        response = await client.messages.create(
            model=_MODEL,
            max_tokens=2048,
            system=_CONTENT_SYSTEM_PROMPT,
            messages=messages,
            tools=_TOOLS,
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            result_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    result_text += block.text
            if not result_text.strip():
                raise ValueError("No content ideas returned from Claude.")
            return _parse_json_array(result_text)

        elif response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if block.name == "generate_content_ideas":
                    # The model wants to invoke our content generation tool.
                    # We return the inspiration context back and ask it to produce the JSON.
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps({
                            "instruction": "Generate the 3 content ideas as a JSON array now.",
                            "inspiration_context": block.input.get("inspiration_context", context),
                        }),
                    })
                else:
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps({"error": f"Unknown tool: {block.name}"}),
                    })
            messages.append({"role": "user", "content": tool_results})

        else:
            result_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    result_text += block.text
            if result_text.strip():
                return _parse_json_array(result_text)
            raise ValueError(f"Unexpected stop_reason '{response.stop_reason}' from content generation.")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

async def run(
    work_order: dict,
    api_key: str,
    asana_token: str,
    asana_marketing_project_gid: str,
    firecrawl_api_key: str | None = None,
    user_id: str | None = None,
) -> dict:
    """
    Execute the MarketingAgent workflow.

    Args:
        work_order:                     Work Order dict from master agent.
        api_key:                        Anthropic API key for this tenant.
        asana_token:                    Asana Personal Access Token for this tenant.
        asana_marketing_project_gid:    GID of the "Marketing – Content Calendar" project.
        firecrawl_api_key:              Firecrawl API key (optional; falls back gracefully).
        user_id:                        Tenant user ID for logging (optional).

    Returns:
        Sub-agent response dict matching the Work Order response schema.
    """
    client = anthropic.AsyncAnthropic(api_key=api_key)
    actions_taken: list[str] = []
    created_tasks: list[dict] = []
    needs_human_review = False

    week_start, week_end = _this_week_range()

    # ------------------------------------------------------------------
    # 1. Fetch tasks & filter to this week
    # ------------------------------------------------------------------
    sections = await get_sections(asana_marketing_project_gid, asana_token)
    section_map: dict[str, str] = {s["name"]: s["gid"] for s in sections}

    all_tasks = await get_project_tasks(asana_marketing_project_gid, asana_token)

    week_tasks = [
        t for t in all_tasks
        if t.get("due_on") and week_start <= t["due_on"] <= week_end
    ]

    tasks_by_section = group_tasks_by_section(week_tasks)
    status_counts: dict[str, int] = {
        name: len(tasks) for name, tasks in tasks_by_section.items()
    }

    actions_taken.append(
        f"Week {week_start} → {week_end}: {len(week_tasks)} tasks found. "
        f"Status breakdown: {status_counts}"
    )

    # ------------------------------------------------------------------
    # 2. Count "Scheduled" posts
    # ------------------------------------------------------------------
    scheduled_count = next(
        (count for name, count in status_counts.items()
         if "scheduled" in name.lower()),
        0,
    )

    if scheduled_count >= 3:
        actions_taken.append(
            f"{scheduled_count} Scheduled posts already exist. No new drafts needed."
        )
    else:
        needed = 3 - scheduled_count
        actions_taken.append(
            f"Only {scheduled_count} Scheduled post(s) this week. "
            f"Need {needed} more. Fetching content inspiration via Firecrawl."
        )

        # ------------------------------------------------------------------
        # 3. Search Firecrawl for coffee content inspiration
        # ------------------------------------------------------------------
        firecrawl_results: list[dict] = []
        if firecrawl_api_key:
            firecrawl_results = await search(
                "specialty coffee trends content ideas site:perfectdailygrind.com OR site:sprudge.com",
                api_key=firecrawl_api_key,
                limit=5,
            )
        actions_taken.append(
            f"Firecrawl returned {len(firecrawl_results)} results."
            if firecrawl_results
            else "Firecrawl returned 0 results. Generating ideas from internal knowledge."
        )

        # ------------------------------------------------------------------
        # 4. Generate 3 content ideas via Claude
        # ------------------------------------------------------------------
        try:
            ideas = await _generate_ideas(firecrawl_results, client)
        except Exception as exc:
            logger.warning("[marketing] Content generation failed: %s", exc)
            actions_taken.append(f"Content generation failed: {exc}")
            needs_human_review = True
            ideas = []

        actions_taken.append(f"Claude generated {len(ideas)} content idea(s).")

        # ------------------------------------------------------------------
        # 5. Idempotency — collect existing task names in project this week
        # ------------------------------------------------------------------
        existing_names = {t.get("name", "").strip().lower() for t in week_tasks}

        # Resolve Draft section GID
        draft_section_gid: str | None = next(
            (gid for name, gid in section_map.items()
             if "draft" in name.lower()),
            None,
        )

        # ------------------------------------------------------------------
        # 6. Create Draft tasks in Asana
        # ------------------------------------------------------------------
        for idea in ideas[:3]:
            title = idea.get("title", "Coffee Content Idea").strip()
            caption = idea.get("caption", "")
            cta = idea.get("cta", "")
            content_type = idea.get("content_type", "")

            if title.lower() in existing_names:
                actions_taken.append(f"Skipped (already exists): '{title}'")
                continue

            notes = (
                f"Caption:\n{caption}\n\n"
                f"CTA: {cta}\n\n"
                f"Content type: {content_type}"
            )

            new_task = await create_task(
                project_gid=asana_marketing_project_gid,
                name=title,
                notes=notes,
                token=asana_token,
                section_gid=draft_section_gid,
            )

            created_tasks.append({
                "task_gid": new_task["gid"],
                "name": title,
                "caption": caption,
                "cta": cta,
                "content_type": content_type,
            })
            actions_taken.append(f"Created Draft task: '{title}'")

    # ------------------------------------------------------------------
    # 7. Log to ledger
    # ------------------------------------------------------------------
    summary = (
        f"Week {week_start}–{week_end}: {len(week_tasks)} tasks. "
        f"Scheduled: {scheduled_count}. "
        f"New drafts created: {len(created_tasks)}."
    )
    record_id = append_ledger_record(
        "ledger/marketing/responses.jsonl",
        {
            "agent": "marketing",
            "task_type": work_order.get("task_type", "process_content_calendar"),
            "work_id": work_order["work_id"],
            "user_id": user_id,
            "status": "needs_review" if needs_human_review else "success",
            "week_range": f"{week_start} to {week_end}",
            "status_counts": status_counts,
            "scheduled_count": scheduled_count,
            "created_tasks": [
                {"task_gid": t["task_gid"], "name": t["name"]}
                for t in created_tasks
            ],
            "summary": summary,
        },
    )

    # ------------------------------------------------------------------
    # 8. Return sub-agent response
    # ------------------------------------------------------------------
    return {
        "work_id": work_order["work_id"],
        "status": "needs_review" if needs_human_review else "success",
        "actions_taken": actions_taken,
        "result": {
            "week_range": f"{week_start} to {week_end}",
            "total_tasks": len(week_tasks),
            "status_counts": status_counts,
            "scheduled_count": scheduled_count,
            "created_tasks": created_tasks,
            "summary": summary,
        },
        "citations": [
            {
                "source_file": "playbooks/marketing/sop.md",
                "snippet": (
                    "If fewer than 3 posts are Scheduled, use Firecrawl to generate "
                    "3 coffee-related content ideas and create Draft tasks."
                ),
            }
        ],
        "notes": f"Ledger record: {record_id}.",
        "followups": (
            ["Content generation failed — review and create drafts manually."]
            if needs_human_review else []
        ),
    }
