"""Benchmark history: PostgreSQL, Supabase REST, or explicit local JSON fallback."""

import json
import os
import re
import tempfile
from pathlib import Path

import httpx


def valid_id(run_id):
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise ValueError("Expected a 32-character hexadecimal run ID.")
    return run_id


class FileStore:
    mode = "temporary_json"

    def __init__(self, directory):
        self.directory = Path(directory)

    def save(self, record):
        run_id = valid_id(record["id"])
        self.directory.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(record, stream)
            os.replace(temporary, self.directory / f"{run_id}.json")
        finally:
            Path(temporary).unlink(missing_ok=True)

    def get(self, run_id):
        path = self.directory / f"{valid_id(run_id)}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def list(self, limit=100):
        paths = sorted(self.directory.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
        return [json.loads(path.read_text(encoding="utf-8")) for path in paths[:limit]]


class PostgresStore:
    mode = "postgresql"

    def __init__(self, url):
        self.url = url

    def connection(self):
        import psycopg
        return psycopg.connect(self.url, connect_timeout=10, prepare_threshold=None,
                               options="-c statement_timeout=10000")

    def save(self, record):
        from psycopg.types.json import Jsonb
        with self.connection() as connection:
            connection.execute("INSERT INTO public.arena_runs (id, started_at, payload) VALUES (%s, %s, %s) "
                               "ON CONFLICT (id) DO UPDATE SET payload = EXCLUDED.payload",
                               (valid_id(record["id"]), record["started_at"], Jsonb(record)))

    def get(self, run_id):
        with self.connection() as connection:
            row = connection.execute("SELECT payload FROM public.arena_runs WHERE id = %s", (valid_id(run_id),)).fetchone()
            return row[0] if row else None

    def list(self, limit=100):
        with self.connection() as connection:
            return [row[0] for row in connection.execute(
                "SELECT payload FROM public.arena_runs ORDER BY started_at DESC LIMIT %s", (limit,)).fetchall()]


class SupabaseStore:
    mode = "supabase"

    def __init__(self, url, key):
        if not url.startswith("https://"):
            raise ValueError("Supabase requires an HTTPS URL.")
        self.url = url.rstrip("/") + "/rest/v1/arena_runs"
        self.headers = {"apikey": key, "Authorization": "Bearer " + key}

    def request(self, method, **kwargs):
        with httpx.Client(timeout=15) as client:
            response = client.request(method, self.url, headers=self.headers, **kwargs)
            response.raise_for_status()
            return response.json() if response.content else None

    def save(self, record):
        with httpx.Client(timeout=15) as client:
            response = client.post(self.url, params={"on_conflict": "id"},
                headers={**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"},
                json={"id": valid_id(record["id"]), "started_at": record["started_at"], "payload": record})
            response.raise_for_status()

    def get(self, run_id):
        rows = self.request("GET", params={"id": "eq." + valid_id(run_id), "select": "payload", "limit": 1})
        return rows[0]["payload"] if rows else None

    def list(self, limit=100):
        return [row["payload"] for row in self.request("GET", params={
            "select": "payload", "order": "started_at.desc", "limit": limit})]


def make_store(settings):
    if settings.database_url:
        return PostgresStore(settings.database_url)
    if settings.supabase_url and settings.service_key:
        return SupabaseStore(settings.supabase_url, settings.service_key)
    return FileStore(settings.data_dir / "history")
