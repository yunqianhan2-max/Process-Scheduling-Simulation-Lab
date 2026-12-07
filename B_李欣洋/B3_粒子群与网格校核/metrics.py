from fractions import Fraction
from typing import Any


def _tick(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer tick")
    return value


def evaluate_scene(case: dict[str, Any], engine_metrics: list[dict[str, Any]]) -> dict[str, Any]:
    processes = case.get("processes")
    if not isinstance(processes, list) or not processes:
        raise ValueError("case must contain a non-empty processes list")

    specs: dict[str, dict[str, Any]] = {}
    for process in processes:
        pid = process.get("pid")
        if not isinstance(pid, str) or not pid or pid in specs:
            raise ValueError("process ids must be unique, non-empty strings")
        urgency = process.get("urgency")
        if isinstance(urgency, bool) or not isinstance(urgency, int) or urgency not in (0, 1):
            raise ValueError(f"invalid urgency for process {pid!r}")
        specs[pid] = process

    observed: dict[str, dict[str, Any]] = {}
    for metric in engine_metrics:
        pid = metric.get("id")
        if pid not in specs or pid in observed:
            raise ValueError(f"unexpected or duplicate engine metric for {pid!r}")
        observed[pid] = metric
        for field in ("response", "turnaround", "maxReadyStreak"):
            _tick(metric.get(field), f"{pid}.{field}")
    if observed.keys() != specs.keys():
        raise ValueError("engine metrics must contain exactly one row per process")

    urgent_ids = [pid for pid, process in specs.items() if process["urgency"] == 1]
    normal_ids = [pid for pid, process in specs.items() if process["urgency"] == 0]
    if not urgent_ids or not normal_ids:
        raise ValueError("each optimization case must contain urgent and normal processes")

    urgent_response = Fraction(
        sum(observed[pid]["response"] for pid in urgent_ids), len(urgent_ids)
    )
    all_turnaround = Fraction(
        sum(observed[pid]["turnaround"] for pid in specs), len(specs)
    )
    normal_max_wait = max(observed[pid]["maxReadyStreak"] for pid in normal_ids)
    objective = (
        Fraction(1, 2) * urgent_response
        + Fraction(3, 10) * all_turnaround
        + Fraction(1, 5) * normal_max_wait
    )

    per_process = [
        {
            "pid": pid,
            "urgency": specs[pid]["urgency"],
            "response": observed[pid]["response"],
            "turnaround": observed[pid]["turnaround"],
            "max_ready_streak": observed[pid]["maxReadyStreak"],
        }
        for pid in specs
    ]

    return {
        "case_id": case["id"],
        "urgent_count": len(urgent_ids),
        "normal_count": len(normal_ids),
        "urgent_average_response": urgent_response,
        "all_average_turnaround": all_turnaround,
        "normal_max_continuous_wait": normal_max_wait,
        "J": objective,
        "end": max(item["finish"] for item in engine_metrics),
        "per_process": per_process,
    }


def fraction_record(value: Fraction) -> dict[str, Any]:
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
        "decimal": float(value),
        "display": f"{float(value):.4f}",
    }
