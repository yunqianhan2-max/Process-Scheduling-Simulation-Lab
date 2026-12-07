import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine_bridge import REPO_ROOT, TASK_DIR


REFERENCE_PATH = TASK_DIR / "reference" / "c1_train_reference.json"
RESULT_DIR = TASK_DIR / "results"
LOG_DIR = TASK_DIR / "logs"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_grid_result(path_arg: str | None) -> tuple[Path, dict[str, Any]]:
    if path_arg:
        result_path = Path(path_arg)
        if not result_path.is_absolute():
            result_path = REPO_ROOT / result_path
    else:
        candidates = sorted(RESULT_DIR.glob("*_grid_primary.json"), key=lambda p: p.stat().st_mtime)
        if not candidates:
            raise FileNotFoundError("No primary grid result exists; run grid_search first")
        result_path = candidates[-1]
    return result_path, json.loads(result_path.read_text(encoding="utf-8"))


def _compare_run(case_id: str, reference: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    checks = {
        "J": round(reference["J"], 4) == round(actual["J"]["decimal"], 4),
        "urgent_average_response": round(reference["urgent_avg_resp"], 4)
        == round(actual["urgent_average_response"]["decimal"], 4),
        "all_average_turnaround": round(reference["all_avg_turn"], 4)
        == round(actual["all_average_turnaround"]["decimal"], 4),
        "normal_max_continuous_wait": reference["normal_max_cw"]
        == actual["normal_max_continuous_wait"],
        "finish_time": reference["finish_t"] == actual["end"],
    }
    reference_processes = reference["per_proc"]
    actual_processes = {item["pid"]: item for item in actual["per_process"]}
    checks["per_process"] = set(reference_processes) == set(actual_processes)
    if checks["per_process"]:
        for pid, expected in reference_processes.items():
            found = actual_processes[pid]
            checks[f"{pid}.response"] = expected["resp"] == found["response"]
            checks[f"{pid}.turnaround"] = expected["turn"] == found["turnaround"]
            checks[f"{pid}.max_ready_streak"] = expected["max_cw"] == found["max_ready_streak"]
    return {
        "case_id": case_id,
        "weight": reference["w"],
        "c1": {
            "J": reference["J"],
            "urgent_avg_resp": reference["urgent_avg_resp"],
            "all_avg_turn": reference["all_avg_turn"],
            "normal_max_cw": reference["normal_max_cw"],
            "finish_t": reference["finish_t"],
        },
        "a2": {
            "J": actual["J"]["decimal"],
            "urgent_avg_resp": actual["urgent_average_response"]["decimal"],
            "all_avg_turn": actual["all_average_turnaround"]["decimal"],
            "normal_max_cw": actual["normal_max_continuous_wait"],
            "finish_t": actual["end"],
        },
        "checks": checks,
        "match": all(checks.values()),
    }


def verify(grid_path: str | None = None) -> dict[str, Any]:
    reference = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    source_path = REPO_ROOT / Path(reference["source_file"])
    current_hash = _sha256(source_path)
    if current_hash != reference["source_sha256"]:
        raise ValueError("C1 reference output changed after the training-only copy was made")

    grid_path_obj, grid = _load_grid_result(grid_path)
    if grid["input"]["holdout_cases_in_input"] is not False:
        raise ValueError("grid result reports that holdout cases were included")
    grid_evaluations = {round(row["weight"], 2): row for row in grid["evaluations"]}
    reference_cases = {case["id"]: case for case in reference["cases"]}
    comparisons = []
    for case_id, reference_case in reference_cases.items():
        for expected in reference_case["runs"]:
            key = round(expected["w"], 2)
            if key not in grid_evaluations:
                raise ValueError(f"grid result does not include reference weight {key:.2f}")
            actual_case = next(
                scene for scene in grid_evaluations[key]["scenes"] if scene["case_id"] == case_id
            )
            comparisons.append(_compare_run(case_id, expected, actual_case))

    return {
        "experiment": "B3_A2_vs_C1_training_crosscheck",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "c1_reference_file": REFERENCE_PATH.relative_to(REPO_ROOT).as_posix(),
        "c1_reference_sha256": _sha256(REFERENCE_PATH),
        "c1_source_file": reference["source_file"],
        "c1_source_sha256": current_hash,
        "a2_grid_result": grid_path_obj.relative_to(REPO_ROOT).as_posix(),
        "case_ids": list(reference_cases),
        "weights": [0.6, 0.1],
        "holdout_cases_used": False,
        "comparisons": comparisons,
        "all_match": all(row["match"] for row in comparisons),
    }


def _write_exclusive(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Cross-check the A2 engine against C1 training references.")
    parser.add_argument("--grid-result", help="grid result JSON path; defaults to the latest primary grid run")
    args = parser.parse_args()
    report = verify(args.grid_result)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    result_path = RESULT_DIR / f"{stamp}_c1_training_crosscheck.json"
    log_path = LOG_DIR / f"{stamp}_c1_training_crosscheck.log"
    report["run_log"] = log_path.relative_to(REPO_ROOT).as_posix()
    _write_exclusive(result_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = [
        f"c1_reference_sha256={report['c1_reference_sha256']}",
        f"c1_source_sha256={report['c1_source_sha256']}",
        f"a2_grid_result={report['a2_grid_result']}",
        "weights=0.60,0.10",
        f"comparisons={len(report['comparisons'])}",
        f"all_match={report['all_match']}",
        f"holdout_cases_used={report['holdout_cases_used']}",
    ]
    _write_exclusive(log_path, "\n".join(lines) + "\n")
    print(json.dumps({"result": result_path.relative_to(REPO_ROOT).as_posix(), "all_match": report["all_match"]}, ensure_ascii=False))
    if not report["all_match"]:
        raise SystemExit("A2 results do not match the C1 training references.")


if __name__ == "__main__":
    main()
