# MarketingAgent — SOP

## Purpose
Review this week's content calendar and generate new Draft posts when supply is low.

---

## Inputs
- `ASANA_MARKETING_PROJECT_GID` (from environment)
- `FIRECRAWL_API_KEY` (from environment)
- Work Order issued by the Master agent

---

## Steps (ordered, do not skip)

1. **Fetch This Week's Tasks**
   - Call `tools/asana_client.get_project_tasks(ASANA_MARKETING_PROJECT_GID)`.
   - Filter to tasks where `due_on` falls within the current calendar week (Mon–Sun).
   - Group by section name.

2. **Count Statuses**
   - Produce a `status_counts` dict: `{section_name: count}`.
   - Identify the count for the "Scheduled" section (case-insensitive match).

3. **Decision Point**
   - If `scheduled_count >= 3`: log status summary. No new tasks needed. Exit.
   - If `scheduled_count < 3`: proceed to steps 4–6.

4. **Search for Inspiration (Firecrawl)**
   - Query: `"specialty coffee trends content ideas site:medium.com OR site:perfectdailygrind.com"`.
   - Retrieve up to 5 results.
   - If Firecrawl returns 0 results, generate ideas from internal knowledge.

5. **Generate 3 Content Ideas (Claude)**
   - Use Firecrawl results as context.
   - For each idea produce:
     - `title` — short descriptive title
     - `caption` — 2–4 sentence social media caption including 3–5 relevant hashtags
     - `cta` — clear call-to-action (e.g., "Shop now", "Try our subscription")
     - `content_type` — one of: `educational`, `promotional`, `inspirational`

6. **Create Draft Tasks in Asana**
   - For each idea, create a task in the project:
     - `name` = idea title
     - `notes` = caption + CTA + content type
     - Place in the "Draft" section if it exists.
   - **Idempotency**: skip creation if a task with the same name already exists
     in the project this week (to prevent duplicates on re-runs).

7. **Log to Ledger**
   - Append a record to `ledger/marketing/responses.jsonl`.
   - Include: `work_id`, `week_range`, `status_counts`, `created_tasks`, `summary`.

---

## Output Schema (sub-agent response)
See `/playbooks/schemas/ledger_record.md` → Sub-Agent Response Record.

## Escalation
- Set `needs_human_review = true` if:
  - Asana API returns an unexpected error
  - Firecrawl fails AND internal knowledge cannot produce ideas

## Constraints
- Only create `Draft` tasks — never create `Scheduled` tasks autonomously.
- Never post actual social content to external platforms.
- Never store Firecrawl full content in the ledger — store URLs and titles only.
