# Ledger

Append-only memory and logs for all agents.

## Structure

```
ledger/
├── shared/          # Shared work order records
│   └── work_orders.jsonl
├── master/          # Master agent run records
│   └── runs.jsonl
└── <agent_name>/    # Sub-agent scoped records (added when sub-agents are defined)
    └── responses.jsonl
```

## Rules

- Prefer append-only writes (never delete history).
- Store structured records (JSONL) with stable schemas — see `/playbooks/schemas/ledger_record.md`.
- Never store secrets here.
- Log external references (e.g., ticket IDs) instead of full payloads when possible.
