import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from .engine_bridge import A2EngineBridge, REPO_ROOT, TASK_DIR
from .metrics import evaluate_scene, fraction_record


INPUT_PATH = TASK_DIR / "train_cases.json"
RESULT_DIR = TASK_DIR / "results"
LOG_DIR = TASK_DIR / "logs"


def grid_weights() -> tuple[Decimal, ...]:
    step = Decimal("0.05")
    return tuple(step * index for index in range(21))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_version(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(REPO_ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(_sha256(path)))
    return digest.hexdigest()


def _fraction_mean(values: list[Fraction]) -> Fraction:
    if not values:
        raise ValueError("cannot average an empty list")
    return sum(values, Fraction(0, 1)) / len(values)


def _load_training_input() -> dict[str, Any]:
    bundle = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    cases = bundle.get("cases")
    if not isinstance(cases, list) or len(cases) != 4:
        raise ValueError("B3 input must contain exactly four training cases")
    if any(item.get("use") != "train" or not item.get("id", "").startswith("T_") for item in cases):
        raise ValueError("B3 input may contain only C1 T_* training cases")
    if any(item.get("seed") != bundle.get("train_seed") for item in cases):
        raise ValueError("training case seed does not match the recorded training seed")
    source_path = REPO_ROOT / Path(bundle["source_file"])
    if _sha256(source_path) != bundle.get("source_sha256"):
        raise ValueError("source training file changed after the B3 input copy was made")
    return bundle


def _format_weight(weight: Decimal) -> str:
    return f"{weight:.2f}"


def _serialize_scene(scene: dict[str, Any]) -> dict[str, Any]:
    return {
        "case_id": scene["case_id"],
        "urgent_count": scene["urgent_count"],
        "normal_count": scene["normal_count"],
        "urgent_average_response": fraction_record(scene["urgent_average_response"]),
        "all_average_turnaround": fraction_record(scene["all_average_turnaround"]),
        "normal_max_continuous_wait": scene["normal_max_continuous_wait"],
        "J": fraction_record(scene["J"]),
        "end": scene["end"],
        "per_process": scene["per_process"],
    }


def _git_value(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def run_grid(label: str = "grid") -> dict[str, Any]:
    bundle = _load_training_input()
    cases = bundle["cases"]
    weights = grid_weights()
    code_paths = [
        TASK_DIR / "grid_search.py",
        TASK_DIR / "metrics.py",
        TASK_DIR / "engine_bridge.py",
        TASK_DIR / "engine_eval.cjs",
        TASK_DIR / "train_cases.json",
        REPO_ROOT / "engine.js",
        REPO_ROOT / "src/b_sched/dispatch.py",
        REPO_ROOT / "src/b_sched/scoring.py",
        REPO_ROOT / "B_李欣洋/B1_评分规则与手算轨迹/scoring.py",
        REPO_ROOT / "B_李欣洋/B2_加权派发与久候保护/dispatch.py",
    ]

    started = time.perf_counter()
    with A2EngineBridge() as engine:
        raw = engine.evaluate_many([float(weight) for weight in weights])
    if len(raw) != len(weights):
        raise RuntimeError("A2 engine returned an unexpected number of weight evaluations")
    case_by_id = {case["id"]: case for case in cases}
    evaluations: list[dict[str, Any]] = []
    exact_costs: list[tuple[Fraction, Decimal, dict[str, Any]]] = []
    for weight, engine_result in zip(weights, raw, strict=True):
        if Decimal(str(engine_result["weight"])) != weight:
            raise RuntimeError("A2 engine returned results in an unexpected weight order")
        scenes = []
        for engine_scene in engine_result["scenes"]:
            case = case_by_id.get(engine_scene["case_id"])
            if case is None:
                raise RuntimeError(f"A2 engine returned an unknown training case {engine_scene['case_id']!r}")
            scenes.append(evaluate_scene(case, engine_scene["metrics"]))
        mean_j = _fraction_mean([scene["J"] for scene in scenes])
        components = {
            "urgent_average_response": _fraction_mean(
                [scene["urgent_average_response"] for scene in scenes]
            ),
            "all_average_turnaround": _fraction_mean(
                [scene["all_average_turnaround"] for scene in scenes]
            ),
            "normal_max_continuous_wait": _fraction_mean(
                [Fraction(scene["normal_max_continuous_wait"], 1) for scene in scenes]
            ),
        }
        entry = {
            "weight": float(weight),
            "weight_text": _format_weight(weight),
            "training_mean_components": {
                key: fraction_record(value) for key, value in components.items()
            },
            "mean_J": fraction_record(mean_j),
            "scenes": [_serialize_scene(scene) for scene in scenes],
            "engine_version": engine_result["scenes"][0]["version"],
        }
        evaluations.append(entry)
        exact_costs.append((mean_j, weight, entry))

    best_cost, best_weight, best_entry = min(exact_costs, key=lambda item: (item[0], item[1]))
    elapsed = time.perf_counter() - started
    source_file = bundle["source_file"]
    source_path = REPO_ROOT / Path(source_file)
    node_version = subprocess.run(
        ["node", "--version"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + f"_{label}"
    git_status = _git_value("status", "--porcelain") or ""
    result = {
        "schema_version": 1,
        "experiment": "B3_grid_search",
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "input": {
            "file": INPUT_PATH.relative_to(REPO_ROOT).as_posix(),
            "sha256": _sha256(INPUT_PATH),
            "source_file": source_file,
            "source_sha256": bundle["source_sha256"],
            "source_file_current_sha256": _sha256(source_path),
            "training_seed": bundle["train_seed"],
            "case_ids": [case["id"] for case in cases],
            "holdout_cases_in_input": False,
        },
        "configuration": {
            "method": "deterministic_grid",
            "weight_start": 0.0,
            "weight_stop": 1.0,
            "step": 0.05,
            "points": len(weights),
            "quantum_tick": bundle["model"]["quantum_tick"],
            "protection": True,
            "reference_wait_tick": bundle["model"]["ref_wait_tick"],
            "protection_threshold_tick": bundle["model"]["protect_cw_threshold_tick"],
            "objective": "0.5*urgent_avg_response + 0.3*all_avg_turnaround + 0.2*normal_max_continuous_wait",
            "scenario_aggregation": "equal mean of the four per-scene J values",
            "tie_break": "exact rational J, then smaller weight",
            "algorithm_random_seed": None,
        },
        "counts": {
            "weight_evaluations": len(weights),
            "scenario_simulations": len(weights) * len(cases),
        },
        "elapsed_seconds": elapsed,
        "best_on_grid": {
            "weight": float(best_weight),
            "weight_text": _format_weight(best_weight),
            "mean_J": fraction_record(best_cost),
            "training_mean_components": best_entry["training_mean_components"],
            "scenes": best_entry["scenes"],
        },
        "evaluations": evaluations,
        "environment": {
            "python": platform.python_version(),
            "node": node_version,
            "a2_engine": evaluations[0]["engine_version"],
            "git_commit": _git_value("rev-parse", "HEAD"),
            "git_worktree_dirty": bool(git_status),
            "code_sha256": _file_version(code_paths),
        },
    }
    return result


def _write_exclusive(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def save_run(result: dict[str, Any]) -> tuple[Path, Path]:
    run_id = result["run_id"]
    result_path = RESULT_DIR / f"{run_id}.json"
    log_path = LOG_DIR / f"{run_id}.log"
    result["run_log"] = log_path.relative_to(REPO_ROOT).as_posix()
    log_lines = [
        f"run_id={run_id}",
        f"input_sha256={result['input']['sha256']}",
        f"source_sha256={result['input']['source_sha256']}",
        f"training_cases={','.join(result['input']['case_ids'])}",
        f"training_seed={result['input']['training_seed']}",
        f"configuration={json.dumps(result['configuration'], ensure_ascii=False, sort_keys=True)}",
    ]
    for entry in result["evaluations"]:
        log_lines.append(
            f"w={entry['weight_text']} mean_J={entry['mean_J']['display']} "
            f"exact={entry['mean_J']['numerator']}/{entry['mean_J']['denominator']}"
        )
    log_lines.extend(
        [
            f"weight_evaluations={result['counts']['weight_evaluations']}",
            f"scenario_simulations={result['counts']['scenario_simulations']}",
            f"elapsed_seconds={result['elapsed_seconds']:.9f}",
            f"best_weight={result['best_on_grid']['weight_text']}",
            f"best_mean_J={result['best_on_grid']['mean_J']['display']}",
        ]
    )
    _write_exclusive(result_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    _write_exclusive(log_path, "\n".join(log_lines) + "\n")
    return result_path, log_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the B3 21-point grid search on C1 training cases.")
    parser.add_argument("--label", default="grid", help="label added to the unique run file names")
    args = parser.parse_args()
    result = run_grid(args.label)
    result_path, log_path = save_run(result)
    print(
        json.dumps(
            {
                "result": result_path.relative_to(REPO_ROOT).as_posix(),
                "log": log_path.relative_to(REPO_ROOT).as_posix(),
                "best_weight": result["best_on_grid"]["weight_text"],
                "mean_J": result["best_on_grid"]["mean_J"]["display"],
                "elapsed_seconds": result["elapsed_seconds"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
