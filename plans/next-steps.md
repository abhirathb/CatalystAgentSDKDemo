# BeanLoop SaaS — Next Steps

## Phase A Complete (What Was Built)

- FastAPI backend with Supabase auth, session/message CRUD, SSE agent streaming
- Agents migrated from claude-agent-sdk to anthropic SDK with async tools
- Next.js 16 frontend with auth, dashboard, and chat UI
- Database schema with RLS (4 tables: profiles, agent_sessions, messages, usage_events)

---

## To Get Phase A Running

### 1. Set Up Supabase

- Create a project at https://supabase.com
- Run `supabase/migrations/001_schema.sql` in the SQL Editor
- Enable Google OAuth in Authentication > Providers (optional)
- Copy your project URL, anon key, and service role key

### 2. Configure Backend Environment

```bash
cp .env.example .env
```

Fill in `.env`:

```
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
ANTHROPIC_API_KEY=your-anthropic-api-key
ASANA_ACCESS_TOKEN=your-asana-token
ASANA_SUPPORT_PROJECT_GID=your-support-project-gid
ASANA_MARKETING_PROJECT_GID=your-marketing-project-gid
FIRECRAWL_API_KEY=your-firecrawl-key
FRONTEND_URL=http://localhost:3000
```

### 3. Configure Frontend Environment

```bash
cd frontend
cp .env.local.example .env.local
```

Fill in `.env.local`:

```
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 4. Run the App

Terminal 1 (backend):
```bash
source .venv/bin/activate
uvicorn backend.main:app --reload
```

Terminal 2 (frontend):
```bash
cd frontend
npm run dev
```

Visit http://localhost:3000

---

## Phase B: Billing + Deployment

Reference: `plans/feat-productize-beanloop-multi-tenant-saas.md` (Phase B section)

### Stripe Backend
- [ ] Implement Stripe customer creation on signup
- [ ] Implement quota enforcement (messages/month + concurrent sessions)
- [ ] Implement billing API routes (checkout, portal, usage, webhook)
- [ ] Integrate quota check into agent_stream endpoint (return 429 with upgrade CTA)

### Billing Frontend
- [ ] Build billing page (plan display, usage count, upgrade/manage buttons)
- [ ] Add quota exceeded banner to chat UI with upgrade link

### Deployment
- [ ] Create Dockerfile for FastAPI backend
- [ ] Create fly.toml (1 instance, auto_stop=false)
- [ ] Configure Vercel for frontend
- [ ] Set environment variables in Fly.io and Vercel

### Stripe Setup
- Create 1 product with 2 prices: Free ($0) and Pro ($29/month)
- No usage meters — count messages in DB

---

## Phase C: Power Features (On Demand)

Only build when users request:

- [ ] **Custom API Tools** — users connect their own APIs (SSRF-protected HTTP executor)
- [ ] **Custom Playbooks** — users change agent behavior (markdown CRUD)
- [ ] **Vector Memory** — cross-session recall (pgvector + OpenAI embeddings)
- [ ] **Model Selection + BYOK** — model dropdown + encrypted key storage
- [ ] **Team Tier** — shared workspaces (organizations table + RLS scoping)
