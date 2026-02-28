"""
agents/marketing.py

MarketingAgent for BeanLoop.

Workflow (per /playbooks/marketing/sop.md):
  1. Fetch all open tasks from "Marketing – Content Calendar" Asana project.
  2. Filter to this week (Mon–Sun by due_on).
  3. Group by section; count "Scheduled" tasks.
  4. If Scheduled < 3:
       a. Search for coffee inspiration via Firecrawl.
       b. Generate 3 content ideas (title, caption, CTA) via Claude Agent SDK.
       c. Create Draft tasks in Asana (idempotency: skip if name already exists).
  5. Log to ledger/marketing/responses.jsonl.

Uses Claude Agent SDK for all Claude calls (OAuth, no API key needed).
Uses tools/asana_client.py and tools/firecrawl_client.py (sync HTTP).
"""

import json
import os
import re
from datetime import date, timedelta

from claude_agent_sdk import (
    query,
    ClaudeAgentOptions,
    ResultMessage,
)

from tools.asana_client import (
    get_project_tasks,
    get_sections,
    group_tasks_by_section,
    create_task,
)
from tools.firecrawl_client import search
from tools.logger import append_ledger_record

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
    # Try direct parse
    try:
        result = json.loads(text)
        return result if isinstance(result, list) else [result]
    except json.JSONDecodeError:
        pass
    # Fallback: extract first [...] block
    match = re.search(r"\[[\s\S]+\]", text)
    if match:
        return json.loads(match.group())
    raise ValueError(f"Cannot parse JSON array from: {raw!r}")


# ---------------------------------------------------------------------------
# AI content generation — one Claude call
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


async def _generate_ideas(firecrawl_results: list[dict]) -> list[dict]:
    """Call Claude (via Agent SDK) to generate 3 content ideas."""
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

    result_text: str | None = None

    async for msg in query(
        prompt=context,
        options=ClaudeAgentOptions(
            system_prompt=_CONTENT_SYSTEM_PROMPT,
            allowed_tools=[],
            max_turns=3,
        ),
    ):
        if isinstance(msg, ResultMessage):
            result_text = msg.result

    if not result_text:
        raise ValueError("No content ideas returned from Claude.")

    return _parse_json_array(result_text)


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

async def run(work_order: dict) -> dict:
    """
    Execute the MarketingAgent workflow.
    Returns a sub-agent response dict matching the Work Order response schema.
    """
    project_gid = os.environ["ASANA_MARKETING_PROJECT_GID"]
    actions_taken: list[str] = []
    created_tasks: list[dict] = []
    needs_human_review = False

    week_start, week_end = _this_week_range()

    # ------------------------------------------------------------------
    # 1. Fetch tasks & filter to this week
    # ------------------------------------------------------------------
    sections = get_sections(project_gid)
    section_map: dict[str, str] = {s["name"]: s["gid"] for s in sections}

    all_tasks = get_project_tasks(project_gid)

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
        firecrawl_results = search(
            "specialty coffee trends content ideas site:perfectdailygrind.com OR site:sprudge.com",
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
            ideas = await _generate_ideas(firecrawl_results)
        except Exception as exc:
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

            # Skip if a task with this name already exists this week
            if title.lower() in existing_names:
                actions_taken.append(
                    f"Skipped (already exists): '{title}'"
                )
                continue

            notes = (
                f"Caption:\n{caption}\n\n"
                f"CTA: {cta}\n\n"
                f"Content type: {content_type}"
            )

            new_task = create_task(
                project_gid=project_gid,
                name=title,
                notes=notes,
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
