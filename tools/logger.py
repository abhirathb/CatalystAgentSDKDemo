"""
tools/logger.py

Structured JSONL logger for the ledger.
Usage:
    from tools.logger import append_ledger_record
    append_ledger_record("ledger/master/runs.jsonl", record_dict)
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


def new_record_id() -> str:
    """Generate a unique record ID."""
    return str(uuid.uuid4())


def utc_now() -> str:
    """Return current UTC time in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat()


def append_ledger_record(ledger_path: str, record: dict) -> str:
    """
    Append a structured record to a JSONL ledger file.

    Automatically injects `record_id` and `timestamp` if not present.
    Returns the record_id.
    """
    if "record_id" not in record:
        record["record_id"] = new_record_id()
    if "timestamp" not in record:
        record["timestamp"] = utc_now()

    path = Path(ledger_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return record["record_id"]


def read_ledger_records(ledger_path: str) -> list[dict]:
    """
    Read all records from a JSONL ledger file.
    Returns an empty list if the file does not exist.
    """
    path = Path(ledger_path)
    if not path.exists():
        return []
    records = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records
