"""Exercise HTTP requests through validation, service logic, and SQLite."""

import pytest
from fastapi.testclient import TestClient

from workflowbench.api import create_app
from workflowbench.database import connect_database
from workflowbench.seed import seed_database


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "support.db"
    seed_database(path)
    return path


@pytest.fixture
def client(db_path):
    with TestClient(create_app(db_path)) as test_client:
        yield test_client


def test_health_directory_and_ticket_details(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ready"}
    assert len(client.get("/customers").json()) == 8
    assert len(client.get("/employees").json()) == 4
    response = client.get("/tickets/104")
    assert response.status_code == 200
    ticket = response.json()
    assert ticket["customer_name"] == "Rahul Mehta"
    assert ticket["assigned_employee_id"] is None
    assert ticket["notes"] == []
    assert "charged twice" in ticket["description"]
    notes = client.get("/tickets/101").json()["notes"]
    assert notes[0]["employee_name"] == "Karan Malhotra"
    assert notes[0]["is_internal"] is True


@pytest.mark.parametrize("query,expected_ids", [
    ({"q": "rAhUl"}, [104, 109]),
    ({"q": "Acme"}, [104, 109]),
    ({"status": "pending", "priority": "medium"}, [102, 110, 116, 119]),
    ({"assigned_employee_id": 1}, [103, 113, 118]),
    ({"customer_id": 1, "unassigned": "true"}, [104, 109]),
    ({"category": "technical", "priority": "urgent"}, [105, 114]),
    ({"q": "%"}, []),
    ({"q": "' OR 1=1 --"}, []),
])
def test_search_combines_filters_and_treats_search_as_data(client, query, expected_ids):
    response = client.get("/tickets", params=query)
    assert response.status_code == 200, response.text
    page = response.json()
    assert [ticket["id"] for ticket in page["items"]] == expected_ids
    assert page["total"] == len(expected_ids)


def test_pagination_is_stable_and_reports_total_matches(client):
    response = client.get("/tickets", params={"limit": 3, "offset": 2})
    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 20
    assert page["limit"] == 3
    assert page["offset"] == 2
    assert [ticket["id"] for ticket in page["items"]] == [103, 104, 105]
    assert client.get("/tickets", params={"offset": 100}).json()["items"] == []


@pytest.mark.parametrize("query", [
    {"status": "closed"},
    {"limit": 101},
    {"offset": -1},
    {"customer_id": 0},
    {"q": "   "},
    {"unassigned": "true", "assigned_employee_id": 1},
    {"unknown_filter": "value"},
])
def test_invalid_search_is_rejected(client, query):
    assert client.get("/tickets", params=query).status_code == 422


def test_update_persists_only_the_target_ticket(client, db_path):
    with connect_database(db_path) as connection:
        others_before = [tuple(row) for row in connection.execute(
            "SELECT * FROM tickets WHERE id != 104 ORDER BY id"
        )]
    response = client.patch("/tickets/104", json={
        "status": "pending", "priority": "high", "assigned_employee_id": 1,
    })
    assert response.status_code == 200, response.text
    ticket = response.json()
    assert ticket["assigned_employee_name"] == "Priya Singh"
    assert ticket["status"] == "pending"
    assert ticket["priority"] == "high"
    assert ticket == client.get("/tickets/104").json()
    with connect_database(db_path) as connection:
        saved = connection.execute(
            "SELECT status, priority, assigned_employee_id FROM tickets WHERE id = 104"
        ).fetchone()
        assert tuple(saved) == ("pending", "high", 1)
        others_after = [tuple(row) for row in connection.execute(
            "SELECT * FROM tickets WHERE id != 104 ORDER BY id"
        )]
    assert others_after == others_before


def test_partial_update_unassignment_and_no_op(client):
    original = client.get("/tickets/101").json()
    changed = client.patch("/tickets/101", json={"priority": "urgent"}).json()
    assert changed["assigned_employee_id"] == original["assigned_employee_id"]
    assert changed["status"] == original["status"]
    unassigned = client.patch("/tickets/101", json={"assigned_employee_id": None}).json()
    assert unassigned["assigned_employee_id"] is None
    assert unassigned["assigned_employee_name"] is None
    assert unassigned["priority"] == "urgent"
    repeated = client.patch("/tickets/101", json={"priority": "urgent"}).json()
    assert repeated == unassigned


@pytest.mark.parametrize("payload", [
    {},
    {"status": None},
    {"priority": None},
    {"priority": "critical"},
    {"assigned_employee_id": True},
    {"assigned_employee_id": "1"},
    {"assigned_employee_id": 0},
    {"subject": "Not an editable field"},
    {"priority": "high", "assigned_employee_id": 999},
])
def test_invalid_updates_leave_the_ticket_unchanged(client, payload):
    before = client.get("/tickets/104").json()
    response = client.patch("/tickets/104", json=payload)
    assert response.status_code == 422, response.text
    assert client.get("/tickets/104").json() == before


def test_add_note_persists_author_and_updates_parent_timestamp(client, db_path):
    response = client.post("/tickets/104/notes", json={
        "employee_id": 1, "body": "  Customer's invoice review requested.  ",
    })
    assert response.status_code == 201, response.text
    note = response.json()
    assert note["body"] == "Customer's invoice review requested."
    assert note["employee_name"] == "Priya Singh"
    assert note["is_internal"] is True
    ticket = client.get("/tickets/104").json()
    assert ticket["notes"] == [note]
    assert ticket["updated_at"] == note["created_at"]
    with connect_database(db_path) as connection:
        saved = connection.execute("SELECT body FROM notes WHERE id = ?", (note["id"],)).fetchone()
        assert saved["body"] == note["body"]
        assert connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 7


@pytest.mark.parametrize("payload", [
    {"employee_id": 1, "body": "   "},
    {"employee_id": 999, "body": "A note"},
    {"employee_id": 1, "body": "A note", "is_internal": "false"},
    {"employee_id": 1, "body": "A note", "unexpected": True},
])
def test_invalid_notes_do_not_change_ticket_or_notes(client, payload):
    before = client.get("/tickets/104").json()
    assert client.post("/tickets/104/notes", json=payload).status_code == 422
    assert client.get("/tickets/104").json() == before


def test_missing_ticket_and_invalid_path_errors(client):
    assert client.get("/tickets/999").status_code == 404
    assert client.patch("/tickets/999", json={"priority": "high"}).status_code == 404
    assert client.post("/tickets/999/notes", json={"employee_id": 1, "body": "A note"}).status_code == 404
    assert client.get("/tickets/0").status_code == 422
    assert client.get("/tickets/not-a-number").status_code == 422


def test_missing_database_is_reported_without_creating_files(tmp_path):
    path = tmp_path / "missing.db"
    application = create_app(path)
    assert not path.exists()
    with TestClient(application) as missing_client:
        assert missing_client.get("/health").status_code == 503
        assert missing_client.get("/tickets").status_code == 503
    assert not path.exists()


def test_app_instances_use_separate_databases(client, tmp_path):
    other_path = tmp_path / "other.db"
    seed_database(other_path)
    with TestClient(create_app(other_path)) as other_client:
        assert other_client.patch("/tickets/104", json={"priority": "urgent"}).status_code == 200
        assert other_client.get("/tickets/104").json()["priority"] == "urgent"
    assert client.get("/tickets/104").json()["priority"] == "medium"
