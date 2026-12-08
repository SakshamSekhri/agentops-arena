CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT NOT NULL UNIQUE CHECK (length(trim(email)) > 0),
    company TEXT NOT NULL CHECK (length(trim(company)) > 0)
);

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    email TEXT NOT NULL UNIQUE CHECK (length(trim(email)) > 0),
    team TEXT NOT NULL CHECK (length(trim(team)) > 0)
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    assigned_employee_id INTEGER REFERENCES employees(id),
    subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
    description TEXT NOT NULL CHECK (length(trim(description)) > 0),
    category TEXT NOT NULL
        CHECK (category IN ('billing', 'account', 'orders', 'technical', 'general')),
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'pending', 'resolved')),
    priority TEXT NOT NULL DEFAULT 'medium'
        CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL CHECK (updated_at >= created_at)
);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY CHECK (id > 0),
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    body TEXT NOT NULL CHECK (length(trim(body)) > 0),
    is_internal INTEGER NOT NULL DEFAULT 1 CHECK (is_internal IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tickets_customer ON tickets(customer_id);
CREATE INDEX IF NOT EXISTS idx_tickets_assignee ON tickets(assigned_employee_id);
CREATE INDEX IF NOT EXISTS idx_tickets_status_priority ON tickets(status, priority);
CREATE INDEX IF NOT EXISTS idx_notes_ticket ON notes(ticket_id);
