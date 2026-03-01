"""
Supabase client factory.

Two client variants:
- admin_client()      — uses service role key; bypasses RLS; for server-side writes
- user_client(token)  — uses anon key + user JWT; respects RLS; preferred for reads

Defense-in-depth: always filter by user_id at the application level AND rely on RLS.
"""

import logging
import os

from supabase import Client, create_client

logger = logging.getLogger(__name__)


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} environment variable is not set")
    return value


def admin_client() -> Client:
    """
    Service-role Supabase client.
    Bypasses Row-Level Security — use only for trusted server-side operations
    (e.g. inserting usage_events that the user cannot forge).
    """
    url = _require_env("SUPABASE_URL")
    service_key = _require_env("SUPABASE_SERVICE_ROLE_KEY")
    return create_client(url, service_key)


def user_client(jwt: str) -> Client:
    """
    Anon-key Supabase client with the user's JWT injected.
    RLS policies enforce auth.uid() = user_id on every query.
    """
    url = _require_env("SUPABASE_URL")
    anon_key = _require_env("SUPABASE_ANON_KEY")
    client = create_client(url, anon_key)
    # Set the user's session token so RLS sees the correct auth.uid()
    client.postgrest.auth(jwt)
    return client
