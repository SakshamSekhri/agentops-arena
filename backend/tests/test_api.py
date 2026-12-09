"""Authenticated MVP API, real fixture execution, and history persistence."""

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.providers.base import Reply, ToolCall
from backend.app.storage import FileStore
from workflowbench.api import create_app

from backend.tests.test_engine import FakeProvider, call


@pytest.fixture
def client(tmp_path):
    settings = Settings(access_token="test-owner-token", groq_api_key="test", gemini_api_key="test", data_dir=tmp_path)
    def factory(name):
        return FakeProvider([call("set_priority", {"ticket_id":109,"priority":"urgent"})])
    app = create_app(arena=True, settings=settings, provider_factory=factory, store=FileStore(tmp_path / "records"))
    with TestClient(app, headers={"Authorization":"Bearer test-owner-token"}) as test_client:
        yield test_client


def test_health_tasks_and_provider_discovery(client):
    assert client.get("/health").json()["storage"] == "temporary_json"
    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 5 and "expected_tickets" not in str(tasks)
    providers = client.get("/api/providers").json()["providers"]
    assert providers[0]["models"] == ["test-model"]


@pytest.mark.parametrize("path", ["/api/tasks","/api/providers","/api/benchmarks","/docs"])
def test_all_nonhealth_routes_require_owner_token(client, path):
    assert client.get(path, headers={"Authorization":"Bearer incorrect"}).status_code == 401


def test_end_to_end_run_trace_evaluation_and_history(client):
    response = client.post("/api/benchmarks/run", json={"task_id":"refund-escalation","provider":"groq","model":"test-model"})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["success"]
    assert client.get("/api/benchmarks").json()[0]["id"] == result["id"]
    assert client.get(f'/api/executions/{result["id"]}/trace').json()["actions"]
    assert client.get(f'/api/executions/{result["id"]}/evaluation').json()["evaluation"]["score"] == 100
    assert client.get(f'/api/benchmarks/{result["id"]}').json() == result


def test_comparison_uses_independent_environments_and_persists_both(client):
    response = client.post("/api/benchmarks/compare",json={"task_id":"refund-escalation","selections":[
        {"provider":"groq","model":"test-model"},{"provider":"gemini","model":"test-model"}]})
    assert response.status_code == 201,response.text
    runs=response.json()["runs"]
    assert all(run["success"] for run in runs)
    assert runs[0]["id"] != runs[1]["id"]
    assert len(client.get("/api/benchmarks").json()) == 2


def test_unknown_tasks_invalid_parameters_and_identifiers(client):
    body={"task_id":"missing","provider":"groq","model":"test-model"}
    assert client.post("/api/benchmarks/run",json=body).status_code == 404
    body.update(task_id="refund-escalation",max_steps=100)
    assert client.post("/api/benchmarks/run",json=body).status_code == 422
    assert client.get("/api/benchmarks/invalid-id").status_code == 422
    assert client.get("/api/benchmarks/" + "0"*32).status_code == 404
    assert client.get("/tickets").status_code == 404


def test_cors_allows_only_configured_frontend(client):
    headers={"Origin":"http://localhost:5173","Access-Control-Request-Method":"POST",
             "Access-Control-Request-Headers":"Authorization,Content-Type"}
    response=client.options("/api/benchmarks/run",headers=headers)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    headers["Origin"]="https://untrusted.example"
    assert client.options("/api/benchmarks/run",headers=headers).status_code == 400


def test_unconfigured_access_gate_fails_closed(tmp_path):
    app=create_app(arena=True,settings=Settings(access_token="",data_dir=tmp_path),store=FileStore(tmp_path))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/benchmarks").status_code == 503


def test_file_history_survives_new_store_and_rejects_traversal(tmp_path):
    first=FileStore(tmp_path)
    row={"id":"a"*32,"status":"running"}
    first.save(row)
    row["status"]="completed"
    first.save(row)
    assert FileStore(tmp_path).get("a"*32) == row
    assert first.list() == [row]
    with pytest.raises(ValueError):
        first.get("../../.env")


def test_custom_json_and_csv_dataset_parse_and_benchmark_run(tmp_path):
    csv_text = "\n".join([
        "id,customer_name,assigned_employee_name,subject,description,category,status,priority",
        "201,Asha Patel,,Double charge,Charged twice on invoice,billing,open,medium",
        "202,Rohan Nair,Dev Sharma,SSO broken,Returns 403,account,pending,high",
    ])
    settings = Settings(access_token="test-owner-token", groq_api_key="test", gemini_api_key="test", data_dir=tmp_path)

    def factory(name):
        return FakeProvider([call("set_priority", {"ticket_id": 201, "priority": "urgent"})])

    app = create_app(arena=True, settings=settings, provider_factory=factory, store=FileStore(tmp_path / "records"))
    with TestClient(app, headers={"Authorization": "Bearer test-owner-token"}) as custom_client:
        parsed = custom_client.post("/api/datasets/parse", json={"format": "csv", "tickets_csv": csv_text})
        assert parsed.status_code == 200, parsed.text
        data = parsed.json()
        assert data["counts"] == {"customers": 2, "employees": 1, "tickets": 2, "notes": 0}

        custom_task = {
            "id": "custom",
            "title": "Escalate Asha ticket",
            "instructions": "Set ticket 201 priority to urgent.",
            "expected_tickets": [{"ticket_id": 201, "changes": {"priority": "urgent"}}],
            "required_notes": [],
        }
        run_resp = custom_client.post("/api/benchmarks/run", json={
            "task_id": "custom",
            "provider": "groq",
            "model": "test-model",
            "custom_dataset": data["dataset"],
            "custom_task": custom_task,
        })
        assert run_resp.status_code == 201, run_resp.text
        result = run_resp.json()
        assert result["success"] and result["snapshot_version"] == "custom-v1"
        assert result["evaluation"]["score"] == 100

        json_bundle = {**data["dataset"], "task": custom_task}
        import json
        parsed_json = custom_client.post("/api/datasets/parse", json={"format": "json", "content": json.dumps(json_bundle)})
        assert parsed_json.status_code == 200, parsed_json.text
        assert parsed_json.json()["task"]["title"] == "Escalate Asha ticket"

        bad = custom_client.post("/api/benchmarks/run", json={
            "task_id": "custom",
            "provider": "groq",
            "model": "test-model",
            "custom_dataset": data["dataset"],
            "custom_task": {**custom_task, "expected_tickets": [{"ticket_id": 999, "changes": {"priority": "urgent"}}]},
        })
        assert bad.status_code == 422
