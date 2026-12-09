"""The Vercel target reuses the core and writes snapshots only to temporary storage."""

import json
import tempfile
from pathlib import Path

from backend.app.config import ROOT, Settings, default_data_dir


def test_vercel_uses_writable_temporary_storage(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("ARENA_DATA_DIR", raising=False)
    expected=Path(tempfile.gettempdir()) / "agentops-arena"
    assert default_data_dir() == expected
    assert Settings().data_dir == expected
    monkeypatch.setenv("ARENA_DATA_DIR", str(expected / "custom"))
    assert Settings().data_dir == expected / "custom"


def test_vercel_routes_preserve_api_prefix_and_set_bounded_duration():
    config=json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert config["services"]["api"]["entrypoint"] == "backend.app.main:app"
    assert config["rewrites"][0] == {"source":"/api/:path*","destination":{"service":"api"}}
    assert {"source":"/","destination":{"service":"web","path":"/index.html"}} in config["rewrites"]
    assert config["services"]["api"]["functions"]["backend/app/main.py"]["maxDuration"] <= 300
    ignored=(ROOT / ".vercelignore").read_text(encoding="utf-8")
    assert ".env\n" in ignored and "data\n" in ignored and ".venv\n" in ignored
