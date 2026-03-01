# feat: Productize BeanLoop into Multi-Tenant Agent SaaS Platform

## Overview

Transform BeanLoop from a single-user CLI tool into a web-accessible multi-tenant product. Ship the simplest thing that works, then iterate based on what users actually ask for.

**Current State**: Single-tenant CLI app, 186 lines of orchestration code, no HTTP layer, no auth, no database, file-based JSONL ledger, env-var credentials.

**Target State**: Web app where users sign up, chat with AI agents in real-time, and pay for usage. FastAPI backend + Next.js frontend + Supabase + Stripe. Deployed on Fly.io + Vercel.

---

## Architecture

```
┌─────────────────────┐     ┌──────────────────────────────┐     ┌──────────────────┐
│   Next.js Frontend  │     │      FastAPI Backend          │     │     Supabase      │
│   (Vercel)          │     │      (Fly.io)                 │     │  (Hosted Postgres)│
│                     │     │                               │     │                   │
│  - Auth UI (4 pages)│────>│  - /api/sessions/*            │────>│  - Auth (JWT)     │
│  - Chat interface   │ JWT │  - /api/messages/*            │ RLS│  - 4 tables       │
│  - SSE consumer     │<────│  - /api/agent/stream (SSE)    │<───│  - Row-Level Sec. │
│  - Billing page     │ SSE │  - /api/billing/*             │    │                   │
└─────────────────────┘     │                               │    └──────────────────┘
                            │  - Agent Executor (async)     │
                            │  - Conversation History Mgmt  │     ┌──────────────────┐
                            │  - Quota Enforcement          │────>│     Stripe        │
                            └──────────────────────────────┘     │  - 2 tiers        │
                                                                  │  - Checkout       │
                                                                  └──────────────────┘
```

### Database Schema (4 tables)

```mermaid
erDiagram
    profiles ||--o{ agent_sessions : "has many"
    agent_sessions ||--o{ messages : "has many"
    agent_sessions ||--o{ usage_events : "generates"

    profiles {
        uuid id PK "references auth.users(id)"
        text display_name
        text plan "free | pro"
        text stripe_customer_id
        timestamptz created_at
    }

    agent_sessions {
        uuid id PK
        uuid user_id FK
        text title
        text status "active | completed | error | cancelled"
        timestamptz created_at
        timestamptz updated_at
    }

    messages {
        uuid id PK
        uuid session_id FK
        uuid user_id FK
        text role "user | assistant | system | tool"
        text content
        jsonb tool_calls "nullable"
        int token_count
        timestamptz created_at
    }

    usage_events {
        uuid id PK
        uuid user_id FK
        uuid session_id FK "nullable"
        text event_type "llm_call | tool_call"
        int input_tokens
        int output_tokens
        timestamptz created_at
    }
```

**Indexes**: `messages(session_id, created_at)`, `agent_sessions(user_id, status, updated_at)`, `usage_events(user_id, created_at)`

**RLS**: `auth.uid() = user_id` on every table + automated cross-tenant isolation test.

### Tier Matrix

| Feature | Free | Pro ($29/mo) |
|---------|------|-------------|
| Messages per month | 50 | 2,000 |
| Concurrent sessions | 1 | 5 |
| History retention | 7 days | 90 days |

---

## Execution Strategy: Claude Code Agent Teams

This plan is optimized for **parallel execution using Claude Code agent teams**. The work naturally decomposes into independent streams that touch completely different files and directories — the ideal case for agent teams.

### Why Agent Teams (not sequential or subagents)

- **Backend API** (`backend/`), **Agent Refactor** (`agents/`, `tools/`), and **Frontend** (`frontend/`) have **zero file overlap**
- Teammates need to coordinate on **shared contracts** (SSE event schema, API signatures, Pydantic models) — agent teams support direct messaging between teammates, which subagents don't
- The work is complex enough that each stream benefits from a full context window
- 3-4 teammates is the sweet spot per the docs (3-5 recommended, 5-6 tasks per teammate)

### Shared Contracts (Must Be Created BEFORE Teammates Start)

The **team lead** creates these contract files first. They are the interface agreements that let all teammates work independently:

**File: `contracts/api_routes.py`** — FastAPI route signatures as abstract stubs
```python
# All teammates build against these signatures
# Backend teammate implements them, Frontend teammate consumes them

# POST /api/sessions → CreateSessionResponse
# GET  /api/sessions → list[SessionSummary]
# GET  /api/sessions/{id} → SessionDetail
# DELETE /api/sessions/{id} → 204

# GET  /api/sessions/{id}/messages → list[Message]
# POST /api/agent/stream → EventSourceResponse (SSE)

# POST /api/billing/checkout → {"url": str}
# POST /api/billing/portal → {"url": str}
# GET  /api/billing/usage → {"messages_used": int, "messages_limit": int}
# POST /api/billing/webhook → 200
```

**File: `contracts/sse_events.py`** — SSE event type definitions
```python
# All teammates build against this contract
SSE_EVENTS = {
    "status":      {"type": "thinking | routing | tool_calling"},
    "text_delta":  {"content": "str"},
    "tool_call":   {"tool": "str", "input": "dict"},
    "tool_result": {"tool": "str", "summary": "str"},
    "error":       {"message": "str", "code": "str"},
    "done":        {"tokens_used": "int", "session_id": "str"},
}
# Events carry monotonically increasing `id` field for ordering
```

**File: `contracts/models.py`** — Shared Pydantic models
```python
# Request/response schemas used by both backend and referenced by frontend types

class CreateSessionRequest(BaseModel):
    title: str | None = None

class SessionSummary(BaseModel):
    id: str
    title: str
    status: str
    created_at: datetime
    updated_at: datetime

class Message(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "system", "tool"]
    content: str
    tool_calls: dict | None = None
    token_count: int
    created_at: datetime

class SendMessageRequest(BaseModel):
    content: str
    session_id: str
```

**File: `supabase/migrations/001_schema.sql`** — Database schema (created by lead)

---

## Phase A: Working Web App (Agent Team Execution)

### Team Structure

```
┌──────────────────────────────────────────────────────────────────┐
│  TEAM LEAD (you / orchestrator)                                  │
│  Creates contracts, spawns teammates, reviews + integrates       │
│                                                                  │
│  Pre-work:                                                       │
│  1. Create contracts/ directory with shared interfaces           │
│  2. Create supabase/migrations/001_schema.sql                    │
│  3. Spawn 3 teammates                                            │
│  4. Wait for all to complete, then integrate + test              │
└──────────────┬──────────────────┬──────────────────┬─────────────┘
               │                  │                  │
    ┌──────────▼──────┐ ┌────────▼────────┐ ┌───────▼──────────┐
    │  TEAMMATE 1     │ │  TEAMMATE 2     │ │  TEAMMATE 3      │
    │  Backend API    │ │  Agent Refactor │ │  Frontend        │
    │                 │ │  + SSE Engine   │ │                  │
    │  Owns:          │ │  Owns:          │ │  Owns:           │
    │  backend/       │ │  agents/        │ │  frontend/       │
    │                 │ │  tools/         │ │                  │
    │  ~6 tasks       │ │  backend/       │ │  ~6 tasks        │
    │                 │ │  agent_executor  │ │                  │
    │                 │ │  streaming.py   │ │                  │
    │  ~5 tasks       │ │                 │ │                  │
    └─────────────────┘ └─────────────────┘ └──────────────────┘
```

### Teammate 1: Backend API (owns `backend/` core files)

**Files owned** (no overlap with other teammates):
```
backend/
  main.py              # FastAPI app, CORS, health check
  auth.py              # Supabase JWT validation
  database.py          # Supabase client factory
  models.py            # Pydantic models (from contracts/models.py)
  routers/
    sessions.py        # /api/sessions/* CRUD
    messages.py        # /api/sessions/{id}/messages (list only — send is via SSE)
```

**Tasks** (6 tasks, ordered):

| # | Task | Depends On | Deliverable |
|---|------|-----------|-------------|
| 1 | Scaffold FastAPI app with CORS, lifespan, health check | contracts/ | `backend/main.py` |
| 2 | Implement Supabase JWT auth dependency | Task 1 | `backend/auth.py` |
| 3 | Implement Supabase client factory (admin + user-scoped) | Task 1 | `backend/database.py` |
| 4 | Create Pydantic models from contracts | contracts/models.py | `backend/models.py` |
| 5 | Implement session CRUD endpoints | Tasks 2, 3, 4 | `backend/routers/sessions.py` |
| 6 | Implement message list endpoint | Tasks 2, 3, 4 | `backend/routers/messages.py` |

**Key constraints**:
- All secrets via `os.environ.get()` — no pydantic-settings
- Defense in depth: app-level `user_id` filtering AND Supabase RLS
- `getUser()` for JWT validation, never `getSession()`

**Dependencies**: `fastapi`, `uvicorn`, `supabase`, `pydantic`, `python-dotenv`

---

### Teammate 2: Agent Refactor + SSE Engine (owns `agents/`, `tools/`, streaming files)

This is the hardest stream. Migrates from `claude-agent-sdk` (CLI subprocess) to `anthropic` Python SDK and builds the SSE streaming layer.

**Files owned** (no overlap with other teammates):
```
agents/
  master.py              # Refactored: tenant-aware, anthropic SDK
  customer_support.py    # Refactored: injected credentials
  marketing.py           # Refactored: injected credentials
tools/
  asana_client.py        # Refactored: async httpx, per-request auth
  firecrawl_client.py    # Refactored: async httpx, per-request auth
backend/
  agent_executor.py      # Core execution engine
  streaming.py           # SSE utilities
  routers/
    agent_stream.py      # POST /api/agent/stream
```

**Tasks** (5 tasks, ordered):

| # | Task | Depends On | Deliverable |
|---|------|-----------|-------------|
| 7 | Migrate `tools/asana_client.py` to async httpx with per-request auth params | — | `tools/asana_client.py` |
| 8 | Migrate `tools/firecrawl_client.py` to async httpx with per-request auth params | — | `tools/firecrawl_client.py` |
| 9 | Migrate all 3 agents from `claude-agent-sdk` to `anthropic` SDK. Implement the tool-use loop (send message → check for tool_use blocks → execute tools → send tool_result → repeat). Accept tenant context (user_id, API key) as params instead of env vars. | Tasks 7, 8 | `agents/master.py`, `agents/customer_support.py`, `agents/marketing.py` |
| 10 | Build SSE streaming utilities: event formatter with IDs, heartbeat (15s), disconnect detection, `X-Accel-Buffering: no` header | contracts/sse_events.py | `backend/streaming.py` |
| 11 | Build agent executor + stream endpoint: loads conversation history, calls master agent, emits SSE events, handles cancellation via `asyncio.Event`, saves messages to DB, includes `asyncio.Semaphore` for Anthropic rate limiting | Tasks 9, 10 | `backend/agent_executor.py`, `backend/routers/agent_stream.py` |

**Conversation history management** (implement in agent_executor.py):
- Load all messages for session from DB
- Sliding window: keep last N messages that fit within ~80% of model context window
- Pass as `messages` array to Anthropic Messages API
- After response, save user message + assistant response to `messages` table

**Cancellation flow** (implement in agent_executor.py):
- Client aborts fetch → server detects via `request.is_disconnected()`
- Set `asyncio.Event` → agent coroutine stops after current step
- Partial response saved to DB
- In-progress tool calls complete (can't interrupt HTTP requests)
- Usage metered for tokens consumed before cancellation

**Dependencies**: `anthropic`, `httpx`, `sse-starlette`

---

### Teammate 3: Frontend (owns `frontend/`)

Builds against the API contract and SSE event schema. Can work entirely in parallel because it only depends on the contracts, not the actual backend implementation.

**Files owned** (no overlap with other teammates):
```
frontend/
  app/
    layout.tsx
    login/page.tsx
    signup/page.tsx
    dashboard/
      page.tsx
      layout.tsx
    session/
      [id]/page.tsx
  components/chat/
    MessageList.tsx
    MessageInput.tsx
    StreamingMessage.tsx
    ToolCallCard.tsx
  lib/
    supabase/client.ts
    supabase/server.ts
    agent-stream.ts
    api.ts               # Typed API client matching contracts/api_routes.py
  middleware.ts
  types.ts               # TypeScript types matching contracts/models.py
```

**Tasks** (6 tasks, ordered):

| # | Task | Depends On | Deliverable |
|---|------|-----------|-------------|
| 12 | Create TypeScript types from contracts + Supabase client setup | contracts/ | `types.ts`, `lib/supabase/client.ts`, `lib/supabase/server.ts`, `lib/api.ts` |
| 13 | Build auth middleware + login/signup pages (email + Google OAuth) | Task 12 | `middleware.ts`, `app/login/page.tsx`, `app/signup/page.tsx` |
| 14 | Build dashboard layout with sidebar + session list page | Task 13 | `app/dashboard/layout.tsx`, `app/dashboard/page.tsx` |
| 15 | Build SSE stream consumer using `fetch()` + `ReadableStream` (POST, not native EventSource) | contracts/sse_events.py | `lib/agent-stream.ts` |
| 16 | Build chat components: MessageList, MessageInput, StreamingMessage, ToolCallCard | Tasks 14, 15 | `components/chat/*.tsx` |
| 17 | Build chat page integrating all components with SSE streaming | Tasks 15, 16 | `app/session/[id]/page.tsx` |

**Key constraints**:
- Next.js App Router (not Pages Router)
- State: just `useState` + `fetch`. No zustand, no react-query.
- Auth middleware: MUST return `supabaseResponse` variable. Use `getUser()`, never `getSession()`.
- SSE client: `fetch()` + `ReadableStream`, not native `EventSource` (need POST body)

**Dependencies**: `@supabase/ssr`, `@supabase/supabase-js`, `react-markdown`, `tailwindcss`

---

### Team Lead: Integration (after all teammates complete)

| # | Task | Depends On | Deliverable |
|---|------|-----------|-------------|
| 18 | Wire `agent_stream.py` router into `main.py` app | Tasks 5, 6, 11 | Updated `backend/main.py` |
| 19 | End-to-end test: signup → create session → send message → see streamed response | Tasks 17, 18 | Working app |
| 20 | Run RLS isolation test (two users, verify cross-tenant data isolation) | Task 19 | Test passing |

---

### Agent Team Prompt (copy-paste to start)

```
Create an agent team to build the BeanLoop SaaS platform. Read the plan at
plans/feat-productize-beanloop-multi-tenant-saas.md for full details.

FIRST: Create these shared contract files before spawning teammates:
- contracts/api_routes.py (API route signatures)
- contracts/sse_events.py (SSE event type definitions)
- contracts/models.py (shared Pydantic models)
- supabase/migrations/001_schema.sql (database schema with RLS)

THEN spawn 3 teammates:

1. "backend-api" — Owns backend/ core files (main.py, auth.py, database.py,
   models.py, routers/sessions.py, routers/messages.py). Builds the FastAPI
   app with Supabase auth and session/message CRUD. Uses Sonnet.

2. "agent-engine" — Owns agents/, tools/, and backend/agent_executor.py,
   backend/streaming.py, backend/routers/agent_stream.py. Migrates agents
   from claude-agent-sdk to anthropic SDK, makes tools async with httpx,
   builds SSE streaming engine. This is the hardest stream. Uses Sonnet.

3. "frontend" — Owns frontend/. Builds the Next.js App Router frontend with
   Supabase auth, session list dashboard, and chat UI with SSE streaming.
   Works against the contract files, not the actual backend. Uses Sonnet.

Require plan approval before teammates make changes. After all complete,
integrate the routers into main.py and run an end-to-end test.
```

---

## Phase B: Billing + Deployment (Agent Team Execution)

### Team Structure

Smaller team — 2 teammates working in parallel:

```
┌──────────────────────────────────────────────────────────┐
│  TEAM LEAD                                                │
│  Pre-work: Dockerfile, fly.toml, Vercel config           │
└──────────────┬──────────────────────┬────────────────────┘
               │                      │
    ┌──────────▼──────┐    ┌──────────▼──────────┐
    │  TEAMMATE 1     │    │  TEAMMATE 2         │
    │  Stripe Backend │    │  Billing Frontend   │
    │                 │    │  + Deploy Config     │
    │  Owns:          │    │  Owns:               │
    │  backend/       │    │  frontend/           │
    │  billing.py     │    │  app/dashboard/      │
    │  quota.py       │    │  billing/page.tsx    │
    │  routers/       │    │                      │
    │  billing.py     │    │  Dockerfile          │
    │                 │    │  fly.toml            │
    └─────────────────┘    └──────────────────────┘
```

### Teammate Tasks

**Teammate 1: Stripe Backend** (4 tasks)

| # | Task | Deliverable |
|---|------|-------------|
| 1 | Implement Stripe customer creation on signup (webhook or inline) | `backend/billing.py` |
| 2 | Implement quota enforcement: check messages/month + concurrent sessions before agent execution | `backend/quota.py` |
| 3 | Implement billing API routes: checkout, portal, usage, webhook | `backend/routers/billing.py` |
| 4 | Integrate quota check into agent_stream endpoint (return 429 with upgrade CTA) | Updated `backend/routers/agent_stream.py` |

**Teammate 2: Billing Frontend + Deployment** (4 tasks)

| # | Task | Deliverable |
|---|------|-------------|
| 5 | Build billing page: plan display, usage count, upgrade/manage buttons (redirect to Stripe) | `frontend/app/dashboard/billing/page.tsx` |
| 6 | Add quota exceeded banner to chat UI with upgrade link | Updated `frontend/app/session/[id]/page.tsx` |
| 7 | Create Dockerfile for FastAPI backend | `Dockerfile` |
| 8 | Create fly.toml (1 instance, persistent VM, auto_stop=false) + Vercel config | `fly.toml` |

**Stripe setup**: 1 product, 2 prices (Free = $0, Pro = $29/month). No usage meters — count messages in DB.

---

## Phase C: Power Features (Post-Launch, On Demand)

Each of these is independent. Build only when users request. Each can be a single-session task (no team needed).

| Feature | Trigger | Scope |
|---------|---------|-------|
| C.1 Custom API Tools | Users ask to connect their own APIs | New tables + SSRF-protected HTTP executor |
| C.2 Custom Playbooks | Users want to change agent behavior | Simple markdown CRUD, f-string injection |
| C.3 Vector Memory | Users want cross-session recall | pgvector + HNSW + OpenAI embeddings |
| C.4 Model Selection + BYOK | Users want cheaper/smarter models | Model dropdown + encrypted key storage |
| C.5 Team Tier | Pro users want shared workspaces | Organizations table + RLS scoping |

---

## Decisions Made

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Execution model | Claude Code Agent Teams (3 teammates) | Work decomposes into zero-overlap file ownership across backend/agents/frontend |
| Number of phases | 3 (A, B, C) | A is one atomic deliverable. B adds revenue. C is on-demand. |
| DB tables | 4 | Cut user_tools, user_secrets, user_playbooks, memories. Add when needed. |
| Pricing tiers | 2 (Free + Pro) | No Team tier until Pro users demand it. |
| Frontend state | `useState` + `fetch` | No zustand, no react-query for 4 pages. |
| Prompt templates | f-strings | No Jinja2. |
| Background jobs | `asyncio.create_task` | No arq, no Redis at 100 users. |
| Logging | stdlib `logging` + JSON | No structlog. |
| SSE fan-out | 1 Fly.io instance | No Redis pub/sub until 500+ connections. |
| Billing | Count messages in DB | No Stripe meters for v1. |

---

## Tech Stack

### Backend (9 packages)
`fastapi`, `uvicorn`, `anthropic`, `supabase`, `httpx`, `sse-starlette`, `stripe`, `pydantic`, `python-dotenv`

### Frontend (5 packages)
`next`, `@supabase/ssr`, `@supabase/supabase-js`, `react-markdown`, `tailwindcss`

### Infrastructure (4 services)
Supabase, Fly.io (1 instance), Vercel, Stripe

---

## Risks and Mitigations

| Risk | Mitigation |
|------|-----------|
| SSE drops on mobile | Heartbeats 15s; show partial response from DB on reconnect |
| Anthropic rate limits | `asyncio.Semaphore`; user-facing 429 with retry |
| RLS misconfigured → data leak | Automated test; app-level user_id checks |
| Fly.io restarts kill streams | Partial responses saved to DB; client reconnects |
| Nobody pays | Find out in Phase B, not Phase 8 |
| Agent teammates edit same file | File ownership is explicit per teammate; zero overlap enforced |

---

## References

### Internal
- Current pipeline: `main.py:34-148`
- Agent SDK to migrate: `agents/master.py:109-118`
- Credential model to refactor: `tools/asana_client.py:25-33`

### External
- [Claude Code Agent Teams](https://code.claude.com/docs/en/agent-teams)
- [Supabase Auth + Next.js](https://supabase.com/docs/guides/auth/server-side/nextjs)
- [Anthropic Python SDK](https://docs.anthropic.com/en/api/messages-streaming)
- [sse-starlette](https://github.com/sysid/sse-starlette)
- [Stripe Checkout](https://docs.stripe.com/payments/checkout)
