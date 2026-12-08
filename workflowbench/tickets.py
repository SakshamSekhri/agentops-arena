"""Reusable ticket operations; HTTP handling lives in the API module."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from workflowbench.database import DEFAULT_DB_PATH, connect_database, table_counts
from workflowbench.models import NoteCreate, TicketSearch, TicketUpdate

TICKET_SELECT = """
    SELECT t.*, c.name AS customer_name, e.name AS assigned_employee_name
    FROM tickets AS t
    JOIN customers AS c ON c.id = t.customer_id
    LEFT JOIN employees AS e ON e.id = t.assigned_employee_id
"""
NOTE_SELECT = """
    SELECT n.*, e.name AS employee_name
    FROM notes AS n
    JOIN employees AS e ON e.id = n.employee_id
"""


class RecordNotFound(Exception):
    """A requested ticket does not exist."""


class InvalidOperation(Exception):
    """An operation references an invalid employee."""


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def fetch_ticket(connection: sqlite3.Connection, ticket_id: int) -> dict:
    row = connection.execute(TICKET_SELECT + " WHERE t.id = ?", (ticket_id,)).fetchone()
    if row is None:
        raise RecordNotFound(f"Ticket {ticket_id} was not found.")
    ticket = dict(row)
    notes = connection.execute(
        NOTE_SELECT + " WHERE n.ticket_id = ? ORDER BY n.id", (ticket_id,)
    ).fetchall()
    ticket["notes"] = [dict(note) for note in notes]
    return ticket


def require_employee(connection: sqlite3.Connection, employee_id: int) -> None:
    row = connection.execute("SELECT id FROM employees WHERE id = ?", (employee_id,)).fetchone()
    if row is None:
        raise InvalidOperation(f"Employee {employee_id} was not found.")


class TicketService:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        self.db_path = Path(db_path).resolve()

    def health(self) -> dict:
        with connect_database(self.db_path) as connection:
            table_counts(connection)
        return {"status": "ok", "database": "ready"}

    def customers(self) -> list[dict]:
        with connect_database(self.db_path) as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM customers ORDER BY id")]

    def employees(self) -> list[dict]:
        with connect_database(self.db_path) as connection:
            return [dict(row) for row in connection.execute("SELECT * FROM employees ORDER BY id")]

    def search(self, filters: TicketSearch) -> dict:
        clauses = []
        parameters = []
        if filters.q:
            # Treat SQL wildcard characters as literal search text.
            escaped = filters.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            columns = ("t.subject", "t.description", "c.name", "c.email", "c.company")
            clauses.append("(" + " OR ".join(
                f"{column} LIKE ? ESCAPE '\\'" for column in columns
            ) + ")")
            parameters.extend([f"%{escaped}%"] * len(columns))
        for column in ("status", "priority", "category", "customer_id", "assigned_employee_id"):
            value = getattr(filters, column)
            if value is not None:
                clauses.append(f"t.{column} = ?")
                parameters.append(value)
        if filters.unassigned:
            clauses.append("t.assigned_employee_id IS NULL")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with connect_database(self.db_path) as connection:
            # Keep the count and page in the same read snapshot.
            connection.execute("BEGIN")
            total = connection.execute(
                "SELECT COUNT(*) FROM tickets t JOIN customers c ON c.id = t.customer_id" + where,
                parameters,
            ).fetchone()[0]
            rows = connection.execute(
                TICKET_SELECT + where + " ORDER BY t.id LIMIT ? OFFSET ?",
                [*parameters, filters.limit, filters.offset],
            ).fetchall()
        return {"items": [dict(row) for row in rows], "total": total,
                "limit": filters.limit, "offset": filters.offset}

    def get(self, ticket_id: int) -> dict:
        with connect_database(self.db_path) as connection:
            connection.execute("BEGIN")
            return fetch_ticket(connection, ticket_id)

    def update(self, ticket_id: int, update: TicketUpdate) -> dict:
        changes = update.model_dump(exclude_unset=True)
        with connect_database(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = fetch_ticket(connection, ticket_id)
            employee_id = changes.get("assigned_employee_id")
            if employee_id is not None:
                require_employee(connection, employee_id)
            if all(current[field] == value for field, value in changes.items()):
                return current
            assignments = [f"{field} = ?" for field in changes]
            connection.execute(
                "UPDATE tickets SET " + ", ".join(assignments) + ", updated_at = ? WHERE id = ?",
                [*changes.values(), utc_timestamp(), ticket_id],
            )
            return fetch_ticket(connection, ticket_id)

    def add_note(self, ticket_id: int, note: NoteCreate) -> dict:
        with connect_database(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            fetch_ticket(connection, ticket_id)
            require_employee(connection, note.employee_id)
            timestamp = utc_timestamp()
            cursor = connection.execute(
                """INSERT INTO notes (ticket_id, employee_id, body, is_internal, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (ticket_id, note.employee_id, note.body, int(note.is_internal), timestamp),
            )
            connection.execute(
                "UPDATE tickets SET updated_at = ? WHERE id = ?", (timestamp, ticket_id)
            )
            return dict(connection.execute(
                NOTE_SELECT + " WHERE n.id = ?", (cursor.lastrowid,)
            ).fetchone())
