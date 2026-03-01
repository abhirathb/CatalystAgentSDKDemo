"""
SSE event type definitions. All teammates build against this contract.
Events carry a monotonically increasing `id` field for ordering.
"""

from typing import TypedDict


class StatusEvent(TypedDict):
    type: str  # "thinking" | "routing" | "tool_calling"


class TextDeltaEvent(TypedDict):
    content: str


class ToolCallEvent(TypedDict):
    tool: str
    input: dict


class ToolResultEvent(TypedDict):
    tool: str
    summary: str


class ErrorEvent(TypedDict):
    message: str
    code: str


class DoneEvent(TypedDict):
    tokens_used: int
    session_id: str


# Event name → payload shape mapping
SSE_EVENTS = {
    "status": StatusEvent,
    "text_delta": TextDeltaEvent,
    "tool_call": ToolCallEvent,
    "tool_result": ToolResultEvent,
    "error": ErrorEvent,
    "done": DoneEvent,
}
