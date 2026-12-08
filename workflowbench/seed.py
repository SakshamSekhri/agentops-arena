"""Build and validate a deterministic, entirely fictional support dataset."""

import csv
import io
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from workflowbench.database import (
    DEFAULT_DB_PATH,
    SCHEMA_PATH,
    connect_database,
    initialize_database,
    table_counts,
)

SEED_VERSION = "support-v1"
CUSTOM_SEED_VERSION = "custom-v1"
DEFAULT_TIMESTAMP = "2026-12-01T09:00:00Z"
Dataset = dict[str, list[dict]]


@dataclass(frozen=True)
class TicketSpec:
    id: int
    customer_id: int
    subject: str
    description: str
    category: str
    status: str
    priority: str
    assigned_employee_id: int | None = None


TICKET_SPECS = (
    TicketSpec(101, 2, "Cannot sign in", "Password reset link expires immediately.",
               "account", "open", "high", 4),
    TicketSpec(102, 3, "Wrong product delivered", "Ordered a keyboard but received a mouse.",
               "orders", "pending", "medium", 3),
    TicketSpec(103, 4, "Invoice address incorrect", "Correct the company address on the November invoice.",
               "billing", "resolved", "low", 1),
    TicketSpec(104, 1, "Duplicate payment", "The same subscription payment was charged twice.",
               "billing", "open", "medium"),
    TicketSpec(105, 5, "Export fails", "CSV export returns an error for large reports.",
               "technical", "open", "urgent", 2),
    TicketSpec(106, 6, "Change account email", "Replace the old work email with the new address.",
               "account", "pending", "low", 4),
    TicketSpec(107, 7, "Shipment delayed", "Order has not moved from the warehouse for three days.",
               "orders", "open", "high", 3),
    TicketSpec(108, 8, "Add team members", "Need instructions for inviting two colleagues.",
               "general", "resolved", "low", 4),
    TicketSpec(109, 1, "Refund not received", "Cancelled order refund is missing after seven days.",
               "billing", "open", "high"),
    TicketSpec(110, 2, "Dashboard loads slowly", "Dashboard takes thirty seconds to load.",
               "technical", "pending", "medium", 2),
    TicketSpec(111, 3, "Cancel unshipped order", "Customer wants to cancel an order before dispatch.",
               "orders", "open", "medium"),
    TicketSpec(112, 4, "Account locked", "Too many login attempts have locked the account.",
               "account", "resolved", "high", 4),
    TicketSpec(113, 5, "Subscription charged after cancellation", "Review a charge after the plan ended.",
               "billing", "pending", "high", 1),
    TicketSpec(114, 6, "Webhook delivery failing", "Notifications to the customer's endpoint are failing.",
               "technical", "open", "urgent", 2),
    TicketSpec(115, 7, "Request product documentation", "Share the getting-started documentation.",
               "general", "open", "low"),
    TicketSpec(116, 8, "Update delivery address", "Customer moved and needs the pending order redirected.",
               "orders", "pending", "medium", 3),
    TicketSpec(117, 2, "Two-factor authentication issue", "New phone cannot receive authentication codes.",
               "account", "open", "high"),
    TicketSpec(118, 3, "Receipt download fixed", "Customer confirms the receipt now downloads correctly.",
               "billing", "resolved", "low", 1),
    TicketSpec(119, 4, "File upload interrupted", "Large file uploads stop before completion.",
               "technical", "pending", "medium", 2),
    TicketSpec(120, 5, "Ask about enterprise plan", "Customer wants details about enterprise features.",
               "general", "open", "low"),
)

INSERTS = {
    "customers": """INSERT INTO customers (id, name, email, company)
                    VALUES (:id, :name, :email, :company)""",
    "employees": """INSERT INTO employees (id, name, email, team)
                    VALUES (:id, :name, :email, :team)""",
    "tickets": """INSERT INTO tickets
                  (id, customer_id, assigned_employee_id, subject, description,
                   category, status, priority, created_at, updated_at)
                  VALUES (:id, :customer_id, :assigned_employee_id, :subject,
                          :description, :category, :status, :priority,
                          :created_at, :updated_at)""",
    "notes": """INSERT INTO notes
                (id, ticket_id, employee_id, body, is_internal, created_at)
                VALUES (:id, :ticket_id, :employee_id, :body, :is_internal, :created_at)""",
}


def build_dataset() -> Dataset:
    """Return fresh records with fixed IDs and UTC times on every call."""
    customer_specs = (
        (1, "Rahul Mehta", "rahul.mehta@example.com", "Acme"),
        (2, "Priya Shah", "priya.shah@example.com", "Northstar Retail"),
        (3, "Aman Verma", "aman.verma@example.com", "Maple Store"),
        (4, "Neha Rao", "neha.rao@example.com", "Cedar Health"),
        (5, "Kabir Das", "kabir.das@example.com", "Orbit Analytics"),
        (6, "Isha Kapoor", "isha.kapoor@example.com", "Harbor Design"),
        (7, "Dev Nair", "dev.nair@example.com", "Summit Logistics"),
        (8, "Sara Ali", "sara.ali@example.com", "Bright Learning"),
    )
    employee_specs = (
        (1, "Priya Singh", "priya.singh@example.com", "Billing"),
        (2, "Arjun Rao", "arjun.rao@example.com", "Technical Support"),
        (3, "Meera Iyer", "meera.iyer@example.com", "Orders"),
        (4, "Karan Malhotra", "karan.malhotra@example.com", "Accounts"),
    )
    start = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    tickets = []
    for index, spec in enumerate(TICKET_SPECS):
        timestamp = (start + timedelta(hours=index)).strftime("%Y-%m-%dT%H:%M:%SZ")
        tickets.append({**asdict(spec), "created_at": timestamp, "updated_at": timestamp})

    note_specs = (
        (1, 101, 4, "Requested a screenshot of the expired reset link."),
        (2, 102, 3, "Waiting for warehouse confirmation of the replacement."),
        (3, 103, 1, "Corrected invoice sent to the customer."),
        (4, 105, 2, "Reproduced the export failure with a large report."),
        (5, 110, 2, "Requested browser details and a sample report."),
        (6, 113, 1, "Reviewing cancellation date against the billing record."),
    )
    note_time = "2026-12-02T12:00:00Z"
    notes = [
        {"id": note_id, "ticket_id": ticket_id, "employee_id": employee_id,
         "body": body, "is_internal": 1, "created_at": note_time}
        for note_id, ticket_id, employee_id, body in note_specs
    ]
    noted_tickets = {note["ticket_id"] for note in notes}
    for ticket in tickets:
        if ticket["id"] in noted_tickets:
            ticket["updated_at"] = note_time
    return {
        "customers": [dict(zip(("id", "name", "email", "company"), row))
                      for row in customer_specs],
        "employees": [dict(zip(("id", "name", "email", "team"), row))
                      for row in employee_specs],
        "tickets": tickets,
        "notes": notes,
    }


def insert_dataset(connection: sqlite3.Connection, dataset: Dataset) -> None:
    """Insert parent rows before their dependents with parameterized SQL."""
    for table, statement in INSERTS.items():
        connection.executemany(statement, dataset[table])


def validate_dataset(dataset: Dataset) -> None:
    """Validate keys, uniqueness, links, and allowed values in a temporary DB."""
    if set(dataset) != set(INSERTS):
        raise ValueError("Dataset must contain customers, employees, tickets, and notes.")
    if any(not dataset[table] for table in ("customers", "employees", "tickets")):
        raise ValueError("Customers, employees, and tickets must not be empty.")
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        insert_dataset(connection, dataset)
    except (sqlite3.Error, KeyError, TypeError) as error:
        raise ValueError(f"Invalid seed dataset: {error}") from error
    finally:
        connection.close()


def _parse_int(value: object, field: str, *, allow_none: bool = False) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if allow_none:
            return None
        raise ValueError(f"Missing integer value for '{field}'.")
    if isinstance(value, bool):
        raise ValueError(f"Expected integer for '{field}', got boolean.")
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid integer for '{field}': {value!r}.") from error


def _parse_bool_flag(value: object, default: bool = True) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return 1 if default else 0
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int) and value in (0, 1):
        return value
    text = str(value).strip().lower()
    if text in ("1", "true", "yes"):
        return 1
    if text in ("0", "false", "no"):
        return 0
    raise ValueError(f"Invalid boolean flag for 'is_internal': {value!r}.")


def _slug_email(name: str, fallback: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", ".", name.strip().lower()).strip(".") or fallback
    return f"{slug}@example.com"


def normalize_dataset(raw: dict) -> Dataset:
    """Coerce and validate a user-supplied support dataset against the SQLite schema."""
    if not isinstance(raw, dict):
        raise ValueError("Dataset payload must be a JSON object.")
    customers_raw = raw.get("customers")
    employees_raw = raw.get("employees")
    tickets_raw = raw.get("tickets")
    notes_raw = raw.get("notes") or []
    if not isinstance(customers_raw, list) or not isinstance(employees_raw, list) or not isinstance(tickets_raw, list):
        raise ValueError("Dataset must include 'customers', 'employees', and 'tickets' arrays.")
    if not isinstance(notes_raw, list):
        raise ValueError("'notes' must be an array when provided.")

    customers = []
    for index, row in enumerate(customers_raw, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Customer #{index} must be an object.")
        name = str(row.get("name", "")).strip()
        email = str(row.get("email") or _slug_email(name, f"customer.{index}")).strip()
        company = str(row.get("company") or "Customer").strip()
        customers.append({
            "id": _parse_int(row.get("id", index), "customers.id"),
            "name": name,
            "email": email,
            "company": company,
        })

    employees = []
    for index, row in enumerate(employees_raw, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Employee #{index} must be an object.")
        name = str(row.get("name", "")).strip()
        email = str(row.get("email") or _slug_email(name, f"employee.{index}")).strip()
        team = str(row.get("team") or "Support").strip()
        employees.append({
            "id": _parse_int(row.get("id", index), "employees.id"),
            "name": name,
            "email": email,
            "team": team,
        })

    start = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    tickets = []
    for index, row in enumerate(tickets_raw, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Ticket #{index} must be an object.")
        default_time = (start + timedelta(hours=index - 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        created_at = str(row.get("created_at") or default_time).strip()
        updated_at = str(row.get("updated_at") or created_at).strip()
        tickets.append({
            "id": _parse_int(row.get("id", 100 + index), "tickets.id"),
            "customer_id": _parse_int(row.get("customer_id"), "tickets.customer_id"),
            "assigned_employee_id": _parse_int(row.get("assigned_employee_id"), "tickets.assigned_employee_id", allow_none=True),
            "subject": str(row.get("subject", "")).strip(),
            "description": str(row.get("description") or row.get("subject", "")).strip(),
            "category": str(row.get("category") or "general").strip().lower(),
            "status": str(row.get("status") or "open").strip().lower(),
            "priority": str(row.get("priority") or "medium").strip().lower(),
            "created_at": created_at,
            "updated_at": updated_at,
        })

    notes = []
    for index, row in enumerate(notes_raw, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Note #{index} must be an object.")
        notes.append({
            "id": _parse_int(row.get("id", index), "notes.id"),
            "ticket_id": _parse_int(row.get("ticket_id"), "notes.ticket_id"),
            "employee_id": _parse_int(row.get("employee_id"), "notes.employee_id"),
            "body": str(row.get("body", "")).strip(),
            "is_internal": _parse_bool_flag(row.get("is_internal"), default=True),
            "created_at": str(row.get("created_at") or DEFAULT_TIMESTAMP).strip(),
        })

    dataset = {"customers": customers, "employees": employees, "tickets": tickets, "notes": notes}
    validate_dataset(dataset)
    return dataset


def _read_csv_rows(text: str, label: str) -> list[dict]:
    cleaned = text.lstrip("\ufeff").strip()
    if not cleaned:
        return []
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError(f"{label} CSV must include a header row.")
    return [{(key or "").strip(): (val.strip() if isinstance(val, str) else val) for key, val in row.items() if key}
            for row in reader if any(str(v or "").strip() for v in row.values())]


def parse_csv_dataset(
    tickets_csv: str,
    *,
    customers_csv: str = "",
    employees_csv: str = "",
    notes_csv: str = "",
) -> Dataset:
    """Parse either table CSVs or a single flat tickets CSV into a validated dataset."""
    ticket_rows = _read_csv_rows(tickets_csv, "tickets")
    if not ticket_rows:
        raise ValueError("Tickets CSV must contain at least one ticket row.")

    customer_rows = _read_csv_rows(customers_csv, "customers")
    employee_rows = _read_csv_rows(employees_csv, "employees")
    note_rows = _read_csv_rows(notes_csv, "notes")

    # Flat single-CSV convenience: derive customers/employees from columns when separate CSVs aren't provided.
    if not customer_rows:
        seen_customers: dict[tuple[str, str], int] = {}
        for row in ticket_rows:
            if row.get("customer_id") and not row.get("customer_name"):
                raise ValueError("Provide customers.csv when tickets.csv only references customer_id.")
            name = row.get("customer_name") or row.get("customer") or ""
            if not name:
                raise ValueError("tickets.csv needs 'customer_name' (or upload customers.csv).")
            email = row.get("customer_email") or _slug_email(name, f"customer.{len(seen_customers) + 1}")
            company = row.get("customer_company") or row.get("company") or "Customer"
            key = (name.lower(), email.lower())
            if key not in seen_customers:
                cid = _parse_int(row.get("customer_id"), "customer_id", allow_none=True) or (len(seen_customers) + 1)
                seen_customers[key] = cid
                customer_rows.append({"id": cid, "name": name, "email": email, "company": company})
            row["customer_id"] = seen_customers[key]

    if not employee_rows:
        seen_employees: dict[tuple[str, str], int] = {}
        for row in ticket_rows:
            name = row.get("assigned_employee_name") or row.get("employee_name") or ""
            if not name:
                continue
            email = row.get("assigned_employee_email") or row.get("employee_email") or _slug_email(name, f"employee.{len(seen_employees) + 1}")
            team = row.get("assigned_employee_team") or row.get("employee_team") or "Support"
            key = (name.lower(), email.lower())
            if key not in seen_employees:
                eid = _parse_int(row.get("assigned_employee_id"), "assigned_employee_id", allow_none=True) or (len(seen_employees) + 1)
                seen_employees[key] = eid
                employee_rows.append({"id": eid, "name": name, "email": email, "team": team})
            row["assigned_employee_id"] = seen_employees[key]
        if not employee_rows:
            employee_rows.append({"id": 1, "name": "Support Agent", "email": "support.agent@example.com", "team": "Support"})

    return normalize_dataset({
        "customers": customer_rows,
        "employees": employee_rows,
        "tickets": ticket_rows,
        "notes": note_rows,
    })


def seed_database(
    db_path: Path = DEFAULT_DB_PATH,
    dataset: Dataset | None = None,
    seed_version: str = SEED_VERSION,
) -> tuple[bool, dict[str, int]]:
    """Seed an empty DB atomically; never overwrite an existing dataset."""
    dataset = build_dataset() if dataset is None else dataset
    validate_dataset(dataset)
    initialize_database(db_path)
    with connect_database(db_path) as connection:
        # Serialize the empty-check and inserts, including concurrent seed calls.
        connection.execute("BEGIN IMMEDIATE")
        marker = connection.execute(
            "SELECT value FROM metadata WHERE key = 'seed_version'"
        ).fetchone()
        counts = table_counts(connection)
        if marker is not None:
            if marker[0] != seed_version:
                raise ValueError("A different seed version exists. Use a new --db path.")
            return False, counts
        if any(counts.values()):
            raise ValueError("Database already contains records. Use a new --db path.")
        insert_dataset(connection, dataset)
        connection.execute(
            "INSERT INTO metadata (key, value) VALUES ('seed_version', ?)",
            (seed_version,),
        )
        counts = table_counts(connection)
    return True, counts
