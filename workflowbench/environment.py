"""Restore a recognized sample environment atomically without replacing files."""

from pathlib import Path

from workflowbench.database import DEFAULT_DB_PATH, DATA_TABLES, connect_database, table_counts
from workflowbench.seed import SEED_VERSION, build_dataset, insert_dataset, validate_dataset


def reset_database(db_path: Path = DEFAULT_DB_PATH) -> dict[str, int]:
    """Restore baseline records or roll back completely if restoration fails."""
    dataset = build_dataset()
    validate_dataset(dataset)
    # Do not initialize a missing or unrecognized database as a side effect.
    with connect_database(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        tables = {
            row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if not row[0].startswith("sqlite_")
        }
        if tables != {"metadata", *DATA_TABLES}:
            raise ValueError("Reset requires a recognized WorkflowBench sample database with no extra tables.")
        marker = connection.execute(
            "SELECT value FROM metadata WHERE key = 'seed_version'"
        ).fetchone()
        if marker is None or marker[0] != SEED_VERSION:
            raise ValueError("Reset requires a WorkflowBench database with the current seed version.")
        # Delete dependents first while keeping foreign keys enabled.
        for table in ("notes", "tickets", "employees", "customers"):
            connection.execute(f"DELETE FROM {table}")
        insert_dataset(connection, dataset)
        return table_counts(connection)
