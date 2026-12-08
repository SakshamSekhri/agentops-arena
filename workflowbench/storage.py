"""Atomically publish generated JSON records within a selected directory."""

import json
import re
import tempfile
from pathlib import Path


def publish_json(directory: Path, record_id: str, value: dict) -> Path:
    if re.fullmatch(r"[a-f0-9]{32}", record_id) is None:
        raise ValueError("Record ID must be a 32-character hexadecimal identifier.")
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{record_id}.json"
    if destination.exists():
        raise ValueError("A report or run with this ID already exists.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=directory,
            prefix=".record-", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, indent=2)
            handle.write("\n")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return destination
