"""Reuse WorkflowBench tools, snapshots, and deterministic grading."""

import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

from workflowbench.agent_tools import TOOL_MODELS, StepLimit, ToolExecutor
from workflowbench.grading import evaluate_task
from workflowbench.llm_agent import SYSTEM_INSTRUCTIONS
from workflowbench.seed import CUSTOM_SEED_VERSION, SEED_VERSION, build_dataset, seed_database
from workflowbench.tasks import TaskDefinition, get_task, public_task, validate_task_against_dataset
from workflowbench.tickets import TicketService, utc_timestamp

from ..providers.base import ProviderError, verify_model
from ..scoring import REFERENCE_CALLS, score_execution

TOOL_DESCRIPTIONS = {
    "search_tickets": "Search support tickets by short customer name or complaint keyword; supports filters.",
    "filter_tickets": "Find tickets matching category, status and assignment conditions.",
    "get_ticket": "Read one ticket and its existing notes. Discover its ID through search first.",
    "list_employees": "Look up employee names and actual IDs for assignments and authored notes.",
    "set_priority": "Set a ticket priority: low, medium, high or urgent.",
    "set_status": "Set a ticket status: open, pending or resolved.",
    "assign_ticket": "Assign a ticket to an existing employee ID.",
    "add_note": "Append exactly one authored support note with the requested text and visibility.",
}


def tool_definitions():
    definitions = []
    for name, description in TOOL_DESCRIPTIONS.items():
        schema = TOOL_MODELS["search_tickets" if name == "filter_tickets" else name].model_json_schema()
        refs = schema.pop("$defs", {})

        def inline(value):
            if isinstance(value, dict):
                if "$ref" in value:
                    return inline(refs[value["$ref"].split("/")[-1]])
                return {key: inline(item) for key, item in value.items() if key not in ("title", "additionalProperties")}
            return [inline(item) for item in value] if isinstance(value, list) else value

        definitions.append({"name": name, "description": description, "parameters": inline(schema)})
    return definitions


async def execute(task_id, provider_name, model, provider, artifact_root: Path, *, max_steps=20,
                  timeout=90, preflight=True, run_id=None, task: TaskDefinition | None = None,
                  dataset: dict | None = None):
    task = task or get_task(task_id)
    snapshot_version = CUSTOM_SEED_VERSION if dataset is not None else SEED_VERSION
    baseline = build_dataset() if dataset is None else dataset
    validate_task_against_dataset(task, baseline)
    run_id = run_id or uuid4().hex
    directory = artifact_root / run_id
    directory.mkdir(parents=True, exist_ok=False)
    environment_path = directory / "environment.db"
    seed_database(environment_path, dataset=dataset, seed_version=snapshot_version)

    def checkpoint(action):
        # Each completed action is on disk even if this synchronous request is interrupted.
        with (directory / "trace.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(action.model_dump_json() + "\n")

    tools = ToolExecutor(TicketService(environment_path), max_steps=max_steps, on_action=checkpoint)
    messages = [{"role": "system", "content": SYSTEM_INSTRUCTIONS},
                {"role": "user", "content": task.instructions}]
    started = utc_timestamp()
    clock = time.perf_counter()
    tokens_in = tokens_out = requests = 0
    latency = 0
    status, answer, error = "completed", "", None
    seen_ids, note_actions = {}, set()
    try:
        async with asyncio.timeout(timeout):
            if preflight:
                await verify_model(provider, model)
            # Bounds model turns too, including repeated responses without useful progress.
            for _ in range(max_steps + 1):
                reply = await provider.complete(model, messages, tool_definitions())
                requests += 1
                latency += reply.latency_ms
                tokens_in += reply.input_tokens
                tokens_out += reply.output_tokens
                if not reply.calls:
                    answer = reply.text[:8000]
                    break
                messages.append(reply.message())
                for call in reply.calls:
                    signature = json.dumps([call.name, call.arguments], sort_keys=True)
                    if call.id in seen_ids:
                        raise ProviderError("Provider repeated a tool-call identifier; stopped to prevent duplicate writes.")
                    seen_ids[call.id] = signature
                    if call.name not in TOOL_DESCRIPTIONS:
                        # Let the existing allowlist record a denied operation.
                        result = tools.call("unauthorized_tool", {"requested_tool": call.name})
                    elif call.name == "add_note" and signature in note_actions:
                        result = tools.call("duplicate_note_blocked", {})
                    else:
                        result = tools.call("search_tickets" if call.name == "filter_tickets" else call.name,
                                            call.arguments)
                        if call.name == "add_note" and result["ok"]:
                            note_actions.add(signature)
                    messages.append({"role": "tool", "call_id": call.id, "name": call.name,
                                     "content": json.dumps(result)})
            else:
                raise StepLimit("Model-turn limit reached.")
    except StepLimit as exception:
        status, error = "limit_reached", str(exception)
    except TimeoutError:
        status, error = "timeout", "Benchmark exceeded its execution timeout. Partial actions were evaluated."
    except ProviderError as exception:
        status, error = "error", str(exception)
    except Exception:
        status, error = "error", "Benchmark execution failed. Partial actions were evaluated."
    finally:
        try:
            await provider.close()
        except Exception:
            # Cleanup must not erase a completed execution's evidence or grade.
            pass
    duration = round((time.perf_counter() - clock) * 1000, 2)
    evaluation = evaluate_task(
        task.id, environment_path, task=task, baseline=baseline, seed_version=snapshot_version
    ).model_dump(mode="json")
    evaluation.pop("source_database", None)
    actions = [action.model_dump(mode="json") for action in tools.actions]
    ref_calls = REFERENCE_CALLS.get(task.id) or (2 + len(task.expected_tickets) + len(task.required_notes))
    metrics = score_execution(task.id, evaluation, actions, reference_calls=ref_calls)
    metrics.update({"duration_ms": duration, "tool_calls": len(actions), "input_tokens": tokens_in,
                    "output_tokens": tokens_out, "total_tokens": tokens_in + tokens_out,
                    "model_requests": requests, "average_model_latency_ms": round(latency / requests, 2) if requests else None,
                    "cost": None})
    return {"id": run_id, "task": public_task(task, seed_version=snapshot_version), "provider": provider_name, "model": model,
            "status": status, "success": status == "completed" and evaluation["success"],
            "started_at": started, "finished_at": utc_timestamp(), "message": answer, "error": error,
            "actions": actions, "evaluation": evaluation, "metrics": metrics,
            "snapshot_version": snapshot_version, "preflight_enabled": preflight}
