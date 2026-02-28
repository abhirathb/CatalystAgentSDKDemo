"""
tools/schema_validator.py

Lightweight schema validation for Work Orders and Sub-agent responses.
Uses required-field checks rather than a heavy dependency like jsonschema.
"""

WORK_ORDER_REQUIRED_FIELDS = [
    "work_id",
    "agent",
    "task_type",
    "goal",
    "context",
    "constraints",
    "allowed_tools",
    "required_outputs",
    "risk_level",
    "needs_human_review",
]

SUB_AGENT_RESPONSE_REQUIRED_FIELDS = [
    "work_id",
    "status",
    "actions_taken",
    "result",
    "citations",
    "notes",
    "followups",
]

MASTER_RESPONSE_REQUIRED_FIELDS = [
    "task_type",
    "priority",
    "needs_human_review",
    "missing_information",
    "actions_taken",
    "summary",
    "next_steps",
    "citations",
]

VALID_RISK_LEVELS = {"low", "medium", "high"}
VALID_STATUSES = {"success", "blocked", "needs_review"}
VALID_PRIORITIES = {"low", "medium", "high"}


def validate_work_order(work_order: dict) -> list[str]:
    """Return a list of validation errors for a Work Order. Empty list = valid."""
    errors = []
    for field in WORK_ORDER_REQUIRED_FIELDS:
        if field not in work_order:
            errors.append(f"Missing required field: {field}")
    if work_order.get("risk_level") not in VALID_RISK_LEVELS:
        errors.append(f"Invalid risk_level: must be one of {VALID_RISK_LEVELS}")
    return errors


def validate_sub_agent_response(response: dict) -> list[str]:
    """Return a list of validation errors for a sub-agent response."""
    errors = []
    for field in SUB_AGENT_RESPONSE_REQUIRED_FIELDS:
        if field not in response:
            errors.append(f"Missing required field: {field}")
    if response.get("status") not in VALID_STATUSES:
        errors.append(f"Invalid status: must be one of {VALID_STATUSES}")
    return errors


def validate_master_response(response: dict) -> list[str]:
    """Return a list of validation errors for a Master agent response."""
    errors = []
    for field in MASTER_RESPONSE_REQUIRED_FIELDS:
        if field not in response:
            errors.append(f"Missing required field: {field}")
    if response.get("priority") not in VALID_PRIORITIES:
        errors.append(f"Invalid priority: must be one of {VALID_PRIORITIES}")
    return errors
