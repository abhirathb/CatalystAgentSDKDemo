"""
tools/file_io.py

Safe file I/O helpers for reading and writing artifacts and state files.
All paths must be within the repo root. Secrets must never be written here.
"""

import json
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.resolve()
ALLOWED_ROOTS = {"artifacts", "ledger", "playbooks"}


def _safe_path(relative_path: str) -> Path:
    """
    Resolve a relative path and ensure it stays within an allowed directory.
    Raises ValueError if the path escapes the repo root or targets a disallowed root.
    """
    resolved = (REPO_ROOT / relative_path).resolve()
    # Ensure it stays inside the repo
    resolved.relative_to(REPO_ROOT)  # raises ValueError if outside
    # Ensure it targets an allowed root
    parts = resolved.relative_to(REPO_ROOT).parts
    if not parts or parts[0] not in ALLOWED_ROOTS:
        raise ValueError(
            f"Path '{relative_path}' must be under one of: {ALLOWED_ROOTS}"
        )
    return resolved


def write_artifact(relative_path: str, content: str) -> str:
    """
    Write a text artifact to /artifacts/<relative_path>.
    Returns the absolute path written.
    """
    path = _safe_path(relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return str(path)


def read_artifact(relative_path: str) -> str:
    """Read a text artifact. Returns empty string if not found."""
    path = _safe_path(relative_path)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def write_state(relative_path: str, state: dict) -> str:
    """
    Write a JSON state file to /ledger/<relative_path>.
    Returns the absolute path written.
    """
    path = _safe_path(relative_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(path)


def read_state(relative_path: str) -> dict:
    """Read a JSON state file. Returns empty dict if not found."""
    path = _safe_path(relative_path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
