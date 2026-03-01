"""
tools/asana_client.py

Async Asana REST API wrapper using httpx.
All auth tokens are passed as parameters per-request (multi-tenant safe).
No secrets read from environment variables.
"""

import httpx

_BASE = "https://app.asana.com/api/1.0"

_TASK_FIELDS = (
    "gid,name,notes,created_at,due_on,completed,"
    "memberships.section.gid,memberships.section.name,"
    "memberships.project.gid"
)


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

async def get_sections(project_gid: str, token: str) -> list[dict]:
    """Return all sections for a project, each with {gid, name}."""
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"{_BASE}/projects/{project_gid}/sections",
            headers=_headers(token),
            params={"opt_fields": "gid,name"},
        )
        resp.raise_for_status()
        return resp.json()["data"]


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

async def get_project_tasks(project_gid: str, token: str) -> list[dict]:
    """
    Fetch all *incomplete* tasks in a project, handling pagination.
    Each task includes memberships so callers can group by section.
    """
    all_tasks: list[dict] = []
    params: dict = {
        "project": project_gid,
        "completed_since": "now",
        "opt_fields": _TASK_FIELDS,
        "limit": 100,
    }
    async with httpx.AsyncClient(timeout=15) as client:
        while True:
            resp = await client.get(
                f"{_BASE}/tasks",
                headers=_headers(token),
                params=params,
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


async def add_comment(task_gid: str, text: str, token: str) -> dict:
    """Add a comment (story) to a task. Returns the created story object."""
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{_BASE}/tasks/{task_gid}/stories",
            headers=_headers(token),
            json={"data": {"text": text}},
        )
        resp.raise_for_status()
        return resp.json()["data"]


async def move_task_to_section(task_gid: str, section_gid: str, token: str) -> None:
    """Move a task into the given section (within the same project)."""
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{_BASE}/sections/{section_gid}/addTask",
            headers=_headers(token),
            json={"data": {"task": task_gid}},
        )
        resp.raise_for_status()


async def create_task(
    project_gid: str,
    name: str,
    token: str,
    notes: str = "",
    section_gid: str | None = None,
) -> dict:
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
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            f"{_BASE}/tasks",
            headers=_headers(token),
            json={"data": data},
        )
        resp.raise_for_status()
        return resp.json()["data"]


# ---------------------------------------------------------------------------
# Helpers (pure Python, no I/O)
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
