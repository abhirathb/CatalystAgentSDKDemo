# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

BeanLoop — a multi-agent AI system for a specialty coffee subscription company. A Master agent classifies user intent and delegates to sub-agents (CustomerSupport, Marketing) via structured Work Orders. Built on the Claude Agent SDK with OAuth authentication.

## Commands

```bash
# Setup (one-time)
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the interactive agent
./run.sh
# or directly:
.venv/bin/python main.py

# Authentication — uses Claude CLI OAuth, not an API key
claude auth login
```

### Required Environment Variables

Copy `.env.example` to `.env` and fill in:

| Variable | Purpose |
|----------|---------|
| `ASANA_ACCESS_TOKEN` | Asana Personal Access Token |
| `ASANA_SUPPORT_PROJECT_GID` | GID of "Support – Inbox" Asana project |
| `ASANA_MARKETING_PROJECT_GID` | GID of "Marketing – Content Calendar" Asana project |
| `FIRECRAWL_API_KEY` | API key from app.firecrawl.dev |

Claude auth is handled via OAuth (`claude auth login`), not an env var.

## Architecture

### Execution Flow

```
User input → main.py::run_pipeline()
  → agents/master.py::run()          # Classifies intent via Claude, returns Work Order JSON
  → if/elif routing (main.py:68-86)  # Dispatches to sub-agent
    → agents/customer_support.py     # OR agents/marketing.py
  → Logs to ledger, prints structured response
```

### Key Patterns

- **Claude Agent SDK usage**: All 3 agents use the same pattern — `async for msg in query(prompt, ClaudeAgentOptions(...))`, consuming only `ResultMessage`. The SDK spawns a CLI subprocess per call. `allowed_tools=[]` everywhere (no SDK tool-use; tools are called manually in Python).
- **Work Order contract**: Master returns a JSON dict with `work_id`, `agent`, `task_type`, `goal`, etc. Sub-agents return `status`, `actions_taken`, `result`, `citations`, `followups`. Schemas defined in `playbooks/schemas/ledger_record.md` and validated by `tools/schema_validator.py`.
- **Credentials via env vars**: `tools/asana_client.py` and `tools/firecrawl_client.py` read tokens from `os.environ` on every call via `_headers()`. No hardcoded secrets.
- **Synchronous HTTP in async code**: Both tool clients use `requests` (blocking) inside async agents. This works for single-user but blocks the event loop under concurrency.

### Directory Structure

| Directory | Purpose | Key Rule |
|-----------|---------|----------|
| `/playbooks` | SOPs, routing rules, schemas, policies | Consult before acting. Don't casually rewrite. |
| `/tools` | Python modules that call external APIs | Never hardcode secrets. Tools change state, don't "think". |
| `/ledger` | Append-only JSONL logs and state | Never delete history. Never store secrets. |
| `/artifacts` | Human-facing outputs (drafts, reports) | Reference ledger IDs when possible. |
| `/agents` | Agent Python modules (master, customer_support, marketing) | Each agent has a matching playbook in `/playbooks/<name>/sop.md`. |

### Sub-Agent Registry

| Agent | Module | Triggers On | External APIs |
|-------|--------|-------------|---------------|
| Master | `agents/master.py` | Every user message | Claude (classification only) |
| CustomerSupport | `agents/customer_support.py` | Support/ticket/billing/complaint intents | Claude + Asana (fetch tickets, post comments, move sections) |
| Marketing | `agents/marketing.py` | Content/social/calendar intents | Claude + Asana + Firecrawl (search web for content inspiration) |

### Adding a New Agent

1. Create `agents/<name>.py` with an `async def run(work_order: dict) -> dict` function
2. Create `playbooks/<name>/sop.md` with the agent's workflow
3. Add `elif target_agent == "<name>"` routing in `main.py:68-86`
4. Add the agent name to Master's system prompt in `agents/master.py:37-38`
5. Create `ledger/<name>/` directory for agent-specific logs

## Engineering Rules

- Always create a Python venv for packages
- Run setup/install commands yourself — only give the user one final execution command (`./run.sh`)
- Assume the user is not technical
- Use Claude OAuth (`claude auth login`) instead of Anthropic API keys
- Prefer append-only writes to ledger (JSONL)
- Check for duplicates before creating Asana tasks/comments (idempotency)
- If an action is irreversible or high-impact, set `needs_human_review = true`

## Productization Plan

A plan exists at `plans/feat-productize-beanloop-multi-tenant-saas.md` to transform this into a multi-tenant SaaS with FastAPI + Next.js + Supabase + Stripe. It is designed for parallel execution via Claude Code agent teams (3 teammates: backend-api, agent-engine, frontend).
