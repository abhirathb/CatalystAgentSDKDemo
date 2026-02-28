# CustomerSupportAgent — SOP

## Purpose
Process open tickets from the "Support – Inbox" Asana project.

---

## Inputs
- `ASANA_SUPPORT_PROJECT_GID` (from environment)
- Work Order issued by the Master agent

## Steps (ordered, do not skip)

1. **Fetch & Group**
   - Call `tools/asana_client.get_project_tasks(ASANA_SUPPORT_PROJECT_GID)`.
   - Group tasks by section name using `tools/asana_client.group_tasks_by_section()`.
   - Record status counts for all sections.

2. **Identify "New" Tickets**
   - Find the section whose name contains "new" (case-insensitive).
   - Sort matching tasks oldest-first by `created_at`.
   - Take at most 2.

3. **Process Each Ticket** (repeat for each of the 2 oldest "New" tickets)

   a. **Categorize** — classify the ticket into exactly one of:
      - `Billing` — payment failures, incorrect charges, refund requests
      - `Subscription` — plan changes, pauses, cancellations, renewals
      - `Shipping` — late delivery, lost package, wrong address
      - `Quality` — bad beans, wrong roast, damaged packaging

   b. **Assign Severity**:
      - `High` — customer threatening churn, order >$100, safety concern
      - `Medium` — delay or partial issue, moderate frustration
      - `Low` — general inquiry, minor inconvenience

   c. **Draft Response** — write a professional, empathetic reply (~3–5 sentences).
      Acknowledge the issue, apologise if warranted, state next steps.

   d. **Add Asana Comment** — post the draft as a comment on the task with format:
      ```
      [Draft Response — {Category} | Severity: {Severity}]

      {draft_response}

      Reason: {severity_reason}
      ```

   e. **Update Status** — move the task to the "In Progress" section if it exists.

4. **Log to Ledger**
   - Append a record to `ledger/customer_support/responses.jsonl`.
   - Include: `work_id`, `status_counts`, `tickets_processed`, `summary`.

---

## Output Schema (sub-agent response)
See `/playbooks/schemas/ledger_record.md` → Sub-Agent Response Record.

## Escalation
- Set `needs_human_review = true` if:
  - Severity is `High`
  - Asana API returns an unexpected error
  - Category cannot be determined

## Constraints
- Never post more than 1 draft comment per ticket per run (check for existing draft comments).
- Never store customer PII in the ledger — log task GIDs and counts only.
