# Master Agent: Routing Playbook

## Purpose
Defines how the Master agent interprets requests and routes work to sub-agents.

---

## Execution Order (Mandatory)

1. Interpret the user's intent and extract constraints.
2. Select the most relevant playbook from `/playbooks`.
3. Draft a minimal plan (sub-agent delegations, tools, ledger updates, artifacts).
4. Issue Work Orders to sub-agents if needed.
5. Execute tools from `/tools` as required.
6. Write a structured record to `/ledger/master/`.
7. Write human-facing output to `/artifacts` when appropriate.
8. Self-check for policy compliance before responding.

---

## Sub-Agent Registry

| Agent Name       | Module                       | Responsibility                                           | Playbook                             |
|------------------|------------------------------|----------------------------------------------------------|--------------------------------------|
| customer_support | agents/customer_support.py   | Fetch, categorize, draft responses for support inbox     | /playbooks/customer_support/sop.md   |
| marketing        | agents/marketing.py          | Review content calendar; generate & create Draft posts   | /playbooks/marketing/sop.md          |

---

## Work Order Template

```json
{
  "work_id": "<unique-id>",
  "agent": "<sub-agent-name>",
  "task_type": "<type>",
  "goal": "<what to accomplish>",
  "context": {},
  "constraints": ["See /playbooks/shared.md"],
  "allowed_tools": [],
  "required_outputs": {},
  "risk_level": "low",
  "needs_human_review": false
}
```

---

## Routing Rules

- If the task is purely informational and no tools are needed → respond directly.
- If the task requires external actions → delegate via Work Order.
- If `risk_level = high` → set `needs_human_review = true` before acting.
- If no relevant playbook exists → escalate to the user.
