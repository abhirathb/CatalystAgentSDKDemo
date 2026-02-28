"""
tools/asana_client.py

Thin Asana REST API wrapper.
All configuration read from environment variables — no secrets hardcoded.

Required env vars:
  ASANA_ACCESS_TOKEN        Personal Access Token from Asana account settings
  ASANA_SUPPORT_PROJECT_GID GID of the "Support – Inbox" project
  ASANA_MARKETING_PROJECT_GID GID of the "Marketing – Content Calendar" project
"""

import os
import requests

_BASE = "https://app.asana.com/api/1.0"

_TASK_FIELDS = (
    "gid,name,notes,created_at,due_on,completed,"
    "memberships.section.gid,memberships.section.name,"
    "memberships.project.gid"
)


def _headers() -> dict:
    token = os.environ.get("ASANA_ACCESS_TOKEN")
    if not token:
        raise RuntimeError("ASANA_ACCESS_TOKEN env var is not set.")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

def get_sections(project_gid: str) -> list[dict]:
    """Return all sections for a project, each with {gid, name}."""
    resp = requests.get(
        f"{_BASE}/projects/{project_gid}/sections",
        headers=_headers(),
        params={"opt_fields": "gid,name"},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["data"]


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def get_project_tasks(project_gid: str) -> list[dict]:
    """
    Fetch all *incomplete* tasks in a project, handling pagination.
    Each task includes memberships so callers can group by section.
    """
    all_tasks: list[dict] = []
    params: dict = {
        "project": project_gid,
        "completed_since": "now",   # incomplete only
        "opt_fields": _TASK_FIELDS,
        "limit": 100,
    }
    while True:
        resp = requests.get(
            f"{_BASE}/tasks",
            headers=_headers(),
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        payload = resp.json()
        all_tasks.extend(payload["data"])
        next_page = payload.get("next_page") or {}
        offset = next_page.get("offset")
        if not offset:
            break
        params["offset"] = offset
    return all_tasks


def add_comment(task_gid: str, text: str) -> dict:
    """Add a comment (story) to a task. Returns the created story object."""
    resp = requests.post(
        f"{_BASE}/tasks/{task_gid}/stories",
        headers=_headers(),
        json={"data": {"text": text}},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["data"]


def move_task_to_section(task_gid: str, section_gid: str) -> None:
    """Move a task into the given section (within the same project)."""
    resp = requests.post(
        f"{_BASE}/sections/{section_gid}/addTask",
        headers=_headers(),
        json={"data": {"task": task_gid}},
        timeout=15,
    )
    resp.raise_for_status()


def create_task(project_gid: str, name: str, notes: str = "",
                section_gid: str | None = None) -> dict:
    """
    Create a task in a project, optionally placing it directly into a section.
    Returns the created task object {gid, name}.
    """
    if section_gid:
        data = {
            "name": name,
            "notes": notes,
            "memberships": [
                {"project": project_gid, "section": section_gid}
            ],
        }
    else:
        data = {
            "name": name,
            "notes": notes,
            "projects": [project_gid],
        }
    resp = requests.post(
        f"{_BASE}/tasks",
        headers=_headers(),
        json={"data": data},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["data"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def group_tasks_by_section(tasks: list[dict]) -> dict[str, list[dict]]:
    """
    Given a flat list of tasks (each with a `memberships` field),
    return {section_name: [task, ...]} grouped by the first membership's section.
    Tasks with no section are grouped under "__unsectioned__".
    """
    grouped: dict[str, list[dict]] = {}
    for task in tasks:
        memberships = task.get("memberships") or []
        if memberships:
            section_name = (
                (memberships[0].get("section") or {}).get("name")
                or "__unsectioned__"
            )
        else:
            section_name = "__unsectioned__"
        grouped.setdefault(section_name, []).append(task)
    return grouped
