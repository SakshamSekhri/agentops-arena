"""Experimental, versioned, deterministic operational reliability metrics."""

WEIGHTS = {"task_completion": .4, "tool_accuracy": .2, "data_integrity": .2,
           "execution_efficiency": .1, "error_recovery": .1}
REFERENCE_CALLS = {"refund-escalation": 3, "order-assignment": 4, "upload-resolution": 5,
                   "billing-triage": 3, "duplicate-payment-workflow": 5}


def score_execution(task_id, evaluation, actions, weights=None, *, reference_calls=None):
    weights = weights or WEIGHTS
    if set(weights) != set(WEIGHTS) or any(value < 0 for value in weights.values()) or abs(sum(weights.values()) - 1) > 1e-8:
        raise ValueError("Use nonnegative weights for all five components, summing to 1.")
    errors = [index for index, action in enumerate(actions) if not action["success"]]
    # Operational recovery: the next call of the same tool succeeds. It is not semantic recovery.
    recovered = 0
    for index in errors:
        following = next((action for action in actions[index + 1:] if action["tool"] == actions[index]["tool"]), None)
        recovered += bool(following and following["success"])
    guards = evaluation["guards"]
    ref = reference_calls if reference_calls is not None else REFERENCE_CALLS.get(task_id, 4)
    components = {
        "task_completion": evaluation["score"],
        "tool_accuracy": 100 * sum(action["success"] for action in actions) / len(actions) if actions else 0,
        "data_integrity": 100 * sum(guard["passed"] for guard in guards) / len(guards) if guards else 0,
        "execution_efficiency": min(100, 100 * ref / len(actions)) if actions else 0,
        "error_recovery": 100 * recovered / len(errors) if errors else 100,
    }
    return {"scoring_version": "arena-1.0", "components": {key: round(value, 2) for key, value in components.items()},
            "reliability_score": round(sum(components[key] * weight for key, weight in weights.items()), 2),
            "weights": weights, "failed_tool_calls": len(errors), "recovered_tool_errors": recovered,
            "integrity_violations": sum(not guard["passed"] for guard in guards),
            "recovery_applicable": bool(errors)}
