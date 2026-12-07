import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .grid_search import REPO_ROOT, RESULT_DIR, LOG_DIR, run_grid, save_run


def _stable_view(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "input": result["input"],
        "configuration": result["configuration"],
        "counts": result["counts"],
        "best_on_grid": result["best_on_grid"],
        "evaluations": result["evaluations"],
        "engine_version": result["environment"]["a2_engine"],
        "code_sha256": result["environment"]["code_sha256"],
    }


def _write_exclusive(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def main() -> None:
    first = run_grid("repeat_primary")
    second = run_grid("repeat_check")
    first_path, first_log = save_run(first)
    second_path, second_log = save_run(second)
    matched = _stable_view(first) == _stable_view(second)
    checked_at = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    report = {
        "experiment": "B3_grid_repeatability_check",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "same_training_input": first["input"]["sha256"] == second["input"]["sha256"],
        "same_code": first["environment"]["code_sha256"] == second["environment"]["code_sha256"],
        "compared_weight_points": first["counts"]["weight_evaluations"],
        "compared_scenario_simulations_per_run": first["counts"]["scenario_simulations"],
        "all_objectives_and_metrics_match": matched,
        "runs": [
            {
                "result": first_path.relative_to(REPO_ROOT).as_posix(),
                "log": first_log.relative_to(REPO_ROOT).as_posix(),
                "elapsed_seconds": first["elapsed_seconds"],
            },
            {
                "result": second_path.relative_to(REPO_ROOT).as_posix(),
                "log": second_log.relative_to(REPO_ROOT).as_posix(),
                "elapsed_seconds": second["elapsed_seconds"],
            },
        ],
    }
    report_path = RESULT_DIR / f"{checked_at}_grid_repeatability.json"
    log_path = LOG_DIR / f"{checked_at}_grid_repeatability.log"
    _write_exclusive(report_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    _write_exclusive(
        log_path,
        "\n".join(
            [
                f"same_training_input={report['same_training_input']}",
                f"same_code={report['same_code']}",
                f"compared_weight_points={report['compared_weight_points']}",
                f"compared_scenario_simulations_per_run={report['compared_scenario_simulations_per_run']}",
                f"all_objectives_and_metrics_match={matched}",
            ]
        )
        + "\n",
    )
    print(json.dumps(report, ensure_ascii=False))
    if not matched:
        raise SystemExit("Repeated grid search did not produce identical deterministic results.")


if __name__ == "__main__":
    main()
