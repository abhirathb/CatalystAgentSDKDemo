-- BeanLoop SaaS: Core schema with Row-Level Security
-- 4 tables: profiles, agent_sessions, messages, usage_events

-- ============================================================
-- 1. profiles — extends Supabase auth.users
-- ============================================================
create table public.profiles (
    id          uuid primary key references auth.users(id) on delete cascade,
    display_name text,
    plan        text not null default 'free' check (plan in ('free', 'pro')),
    stripe_customer_id text,
    created_at  timestamptz not null default now()
);

alter table public.profiles enable row level security;

create policy "Users can read own profile"
    on public.profiles for select
    using (auth.uid() = id);

create policy "Users can update own profile"
    on public.profiles for update
    using (auth.uid() = id);

-- Auto-create profile on signup
create or replace function public.handle_new_user()
returns trigger as $$
begin
    insert into public.profiles (id, display_name)
    values (new.id, coalesce(new.raw_user_meta_data->>'display_name', new.email));
    return new;
end;
$$ language plpgsql security definer;

create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.handle_new_user();

-- ============================================================
-- 2. agent_sessions
-- ============================================================
create table public.agent_sessions (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references auth.users(id) on delete cascade,
    title       text not null default 'New Session',
    status      text not null default 'active'
                check (status in ('active', 'completed', 'error', 'cancelled')),
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

create index idx_agent_sessions_user_status
    on public.agent_sessions(user_id, status, updated_at desc);

alter table public.agent_sessions enable row level security;

create policy "Users can CRUD own sessions"
    on public.agent_sessions for all
    using (auth.uid() = user_id);

-- ============================================================
-- 3. messages
-- ============================================================
create table public.messages (
    id          uuid primary key default gen_random_uuid(),
    session_id  uuid not null references public.agent_sessions(id) on delete cascade,
    user_id     uuid not null references auth.users(id) on delete cascade,
    role        text not null check (role in ('user', 'assistant', 'system', 'tool')),
    content     text not null,
    tool_calls  jsonb,
    token_count int not null default 0,
    created_at  timestamptz not null default now()
);

create index idx_messages_session_created
    on public.messages(session_id, created_at);

alter table public.messages enable row level security;

create policy "Users can read own messages"
    on public.messages for select
    using (auth.uid() = user_id);

create policy "Users can insert own messages"
    on public.messages for insert
    with check (auth.uid() = user_id);

-- ============================================================
-- 4. usage_events
-- ============================================================
create table public.usage_events (
    id              uuid primary key default gen_random_uuid(),
    user_id         uuid not null references auth.users(id) on delete cascade,
    session_id      uuid references public.agent_sessions(id) on delete set null,
    event_type      text not null check (event_type in ('llm_call', 'tool_call')),
    input_tokens    int not null default 0,
    output_tokens   int not null default 0,
    created_at      timestamptz not null default now()
);

create index idx_usage_events_user_created
    on public.usage_events(user_id, created_at);

alter table public.usage_events enable row level security;

create policy "Users can read own usage"
    on public.usage_events for select
    using (auth.uid() = user_id);

create policy "Users can insert own usage"
    on public.usage_events for insert
    with check (auth.uid() = user_id);
