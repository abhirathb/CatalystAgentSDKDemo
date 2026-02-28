# Ledger Record Schemas

## Base Record Schema

All ledger records (JSONL) must conform to this base schema:

```json
{
  "record_id": "string (UUID or timestamp-based, unique)",
  "timestamp": "string (ISO 8601)",
  "agent": "string",
  "task_type": "string",
  "status": "success | blocked | needs_review",
  "summary": "string"
}
```

---

## Master Run Record

Extends the base schema. Written to `/ledger/master/runs.jsonl`.

```json
{
  "record_id": "string",
  "timestamp": "string",
  "agent": "master",
  "task_type": "string",
  "status": "success | blocked | needs_review",
  "summary": "string",
  "work_orders_issued": ["work_id1", "work_id2"],
  "tools_called": ["tool_name1"],
  "artifact_paths": ["string"],
  "needs_human_review": false,
  "notes": "string"
}
```

---

## Work Order Record

Written to `/ledger/shared/work_orders.jsonl` when a Work Order is created.

```json
{
  "record_id": "string",
  "timestamp": "string",
  "work_id": "string",
  "agent": "string (target sub-agent)",
  "task_type": "string",
  "goal": "string",
  "risk_level": "low | medium | high",
  "status": "pending | success | blocked | needs_review",
  "response_summary": "string"
}
```

---

## Sub-Agent Response Record

Written to `/ledger/<agent_name>/responses.jsonl`.

```json
{
  "record_id": "string",
  "timestamp": "string",
  "work_id": "string",
  "agent": "string",
  "task_type": "string",
  "status": "success | blocked | needs_review",
  "actions_taken": ["string"],
  "result": {},
  "citations": [{"source_file": "string", "snippet": "string"}],
  "notes": "string",
  "followups": ["string"]
}
```
