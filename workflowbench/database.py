"""SQLite connections, schema creation, and read-only dataset inspection."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "workflowbench.db"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")
DATA_TABLES = ("customers", "employees", "tickets", "notes")


@contextmanager
def connect_database(
    db_path: Path = DEFAULT_DB_PATH, *, create: bool = False
) -> Iterator[sqlite3.Connection]:
    """Enable foreign keys, commit successful writes, and always close."""
    path = Path(db_path).resolve()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
    else:
        # mode=rw prevents an inspection command creating an empty database.
        connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create missing tables without deleting existing records."""
    with connect_database(db_path, create=True) as connection:
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    """Count only the fixed application tables; no user-provided SQL names."""
    return {
        table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in DATA_TABLES
    }


def database_summary(db_path: Path = DEFAULT_DB_PATH) -> dict:
    """Return counts and ticket distributions for inspecting the seed."""
    with connect_database(db_path) as connection:
        counts = table_counts(connection)
        by_status = dict(
            connection.execute(
                "SELECT status, COUNT(*) FROM tickets GROUP BY status ORDER BY status"
            ).fetchall()
        )
        by_priority = dict(
            connection.execute(
                "SELECT priority, COUNT(*) FROM tickets GROUP BY priority ORDER BY priority"
            ).fetchall()
        )
    return {"counts": counts, "by_status": by_status, "by_priority": by_priority}


def list_tickets(db_path: Path = DEFAULT_DB_PATH) -> list[dict]:
    """Join ticket records to readable customer and employee names."""
    with connect_database(db_path) as connection:
        rows = connection.execute(
            """
            SELECT t.id, c.name AS customer, t.subject, t.status, t.priority,
                   e.name AS assigned_to
            FROM tickets AS t
            JOIN customers AS c ON c.id = t.customer_id
            LEFT JOIN employees AS e ON e.id = t.assigned_employee_id
            ORDER BY t.id
            """
        ).fetchall()
    return [dict(row) for row in rows]
