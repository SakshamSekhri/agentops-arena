"""Server-only environment configuration."""

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def default_data_dir():
    if os.getenv("VERCEL"):
        return Path(tempfile.gettempdir()) / "agentops-arena"
    return ROOT / "data" / "arena"


@dataclass
class Settings:
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""), repr=False)
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""), repr=False)
    access_token: str = field(default_factory=lambda: os.getenv("ARENA_ACCESS_TOKEN", ""), repr=False)
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""), repr=False)
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    service_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""), repr=False)
    frontend_url: str = field(default_factory=lambda: os.getenv("FRONTEND_URL", "http://localhost:5173"))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("ARENA_DATA_DIR", str(default_data_dir()))))
