"""Fresh environments, bounded agent execution, action traces, and grading."""

import asyncio
import os
import re
from pathlib import Path
from typing import Any, Callable, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from workflowbench.agent_tools import ActionRecord, StepLimit, ToolExecutor
from workflowbench.database import DEFAULT_DB_PATH
from workflowbench.demo_agent import run_demo
from workflowbench.grading import EvaluationReport, evaluate_task
from workflowbench.reports import ReportStore
from workflowbench.seed import seed_database
from workflowbench.storage import publish_json
from workflowbench.tasks import get_task, public_task
from workflowbench.tickets import RecordNotFound, TicketService, utc_timestamp

DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"


class RunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_version: Literal[1] = 1
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    task: dict[str, Any]
    agent: Literal["demo", "ollama"]
    model: str | None
    status: Literal["completed", "error", "limit_reached", "timeout"]
    message: str
    started_at: str
    finished_at: str
    environment_path: str
    success: bool
    actions: list[ActionRecord]
    evaluation: EvaluationReport


class RunStore:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH):
        database = Path(db_path).resolve()
        self.directory = database.with_name(database.name + ".runs")

    def save(self, run: RunRecord) -> Path:
        return publish_json(self.directory, run.id, run.model_dump(mode="json"))

    def list(self, limit: int = 20) -> list[RunRecord]:
        records = [RunRecord.model_validate_json(path.read_text(encoding="utf-8"))
                   for path in self.directory.glob("*.json")]
        return sorted(records, key=lambda run: (run.started_at, run.id), reverse=True)[:limit]

    def get(self, run_id: str | None = None) -> RunRecord:
        if run_id is None:
            records = self.list(1)
            if not records:
                raise RecordNotFound("No agent runs found. Use run TASK_ID first.")
            return records[0]
        normalized = run_id.lower()
        if re.fullmatch(r"[a-f0-9]{8,32}", normalized) is None:
            raise ValueError("Run ID must be 8 to 32 hexadecimal characters.")
        matches = list(self.directory.glob(f"{normalized}*.json"))
        if not matches:
            raise RecordNotFound(f"Run '{run_id}' was not found.")
        if len(matches) != 1:
            raise ValueError("Run ID prefix is ambiguous. Supply a longer ID.")
        return RunRecord.model_validate_json(matches[0].read_text(encoding="utf-8"))


def run_task(task_id: str, db_path: Path = DEFAULT_DB_PATH, *, agent: str = "demo",
             model: str | None = None, max_steps: int = 20, timeout: float = 180,
             on_action: Callable[[ActionRecord], None] | None = None) -> RunRecord:
    definition = get_task(task_id)
    if agent not in ("demo", "ollama"):
        raise ValueError("Agent must be demo or ollama.")
    if not 1 <= max_steps <= 100 or not 1 <= timeout <= 600:
        raise ValueError("Use 1-100 tool calls and a 1-600 second timeout.")
    if agent == "ollama":
        from workflowbench.llm_agent import require_sdk
        require_sdk()
        model = model or os.environ.get("WORKFLOWBENCH_OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    else:
        model = None
    store = RunStore(db_path)
    run_id = uuid4().hex
    environment_directory = store.directory / run_id
    environment_directory.mkdir(parents=True, exist_ok=False)
    environment_path = environment_directory / "environment.db"
    seed_database(environment_path)
    tools = ToolExecutor(TicketService(environment_path), max_steps=max_steps, on_action=on_action)
    started = utc_timestamp()
    status = "completed"
    try:
        if agent == "demo":
            message = run_demo(definition.id, tools)
        else:
            from workflowbench.llm_agent import run_ollama
            message = asyncio.run(run_ollama(definition.instructions, tools, model, timeout))
    except StepLimit as error:
        status, message = "limit_reached", str(error)
    except TimeoutError:
        status, message = "timeout", "The local agent exceeded its time limit. Review its actions before retrying."
    except Exception as error:
        # Do not persist provider exception bodies, headers, or credentials.
        status = "error"
        message = (f"Agent execution failed ({type(error).__name__}). "
                   "For Ollama, check that the server is running and the selected model supports tools.")
    evaluation = evaluate_task(task_id, environment_path)
    record = RunRecord(
        id=run_id, task=public_task(definition), agent=agent, model=model,
        status=status, message=message, started_at=started, finished_at=utc_timestamp(),
        environment_path=str(environment_path), success=status == "completed" and evaluation.success,
        actions=tools.actions, evaluation=evaluation,
    )
    ReportStore(db_path).save(evaluation)
    store.save(record)
    return record
