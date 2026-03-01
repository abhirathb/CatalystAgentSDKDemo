"""
Pydantic models for the BeanLoop API.
Mirrors contracts/models.py — this is the authoritative runtime version.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


# ============================================================
# Sessions
# ============================================================

class CreateSessionRequest(BaseModel):
    title: str | None = None


class SessionSummary(BaseModel):
    id: str
    title: str
    status: str  # "active" | "completed" | "error" | "cancelled"
    created_at: datetime
    updated_at: datetime


class SessionDetail(SessionSummary):
    """Extends SessionSummary. Add extra fields here when needed."""
    pass


class CreateSessionResponse(BaseModel):
    id: str
    title: str
    status: str
    created_at: datetime


# ============================================================
# Messages
# ============================================================

class Message(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "system", "tool"]
    content: str
    tool_calls: dict | None = None
    token_count: int
    created_at: datetime


# ============================================================
# Agent Streaming
# ============================================================

class SendMessageRequest(BaseModel):
    content: str
    session_id: str


# ============================================================
# Billing
# ============================================================

class UsageResponse(BaseModel):
    messages_used: int
    messages_limit: int


class CheckoutResponse(BaseModel):
    url: str


class PortalResponse(BaseModel):
    url: str
