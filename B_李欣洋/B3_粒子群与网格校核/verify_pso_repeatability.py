import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine_bridge import REPO_ROOT
from .pso_search import LOG_DIR, RESULT_DIR, SEEDS, _write_exclusive, run_seed, save_seed_run


def _stable_view(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "seed": result["seed"],
        "input": result["input"],
        "configuration": result["configuration"],
        "counts": result["counts"],
        "grid_comparison": result["grid_comparison"],
        "best_on_training": result["best_on_training"],
        "history": [
            {
                key: value
                for key, value in row.items()
                if key not in {"round_elapsed_seconds", "cumulative_elapsed_seconds"}
            }
            for row in result["history"]
        ],
        "code_sha256": result["environment"]["code_sha256"],
        "a2_engine": result["environment"]["a2_engine"],
    }


def verify(seed: int = SEEDS[0]) -> dict[str, Any]:
    first = run_seed(seed)
    second = run_seed(seed)
    matched = _stable_view(first) == _stable_view(second)
    first_path, first_log = save_seed_run(first, label="repeat_primary")
    second_path, second_log = save_seed_run(second, label="repeat_check")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return {
        "experiment": "B3_pso_repeatability_check",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "same_training_input": first["input"]["sha256"] == second["input"]["sha256"],
        "same_code": first["environment"]["code_sha256"] == second["environment"]["code_sha256"],
        "weight_evaluations_per_run": first["counts"]["weight_evaluations"],
        "scenario_simulations_per_run": first["counts"]["scenario_simulations"],
        "all_positions_metrics_and_best_values_match": matched,
        "timing_values_excluded_from_equality_check": True,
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
        "holdout_cases_used": False,
        "run_id": f"{stamp}_pso_repeatability",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Repeat one fixed B3 PSO seed and compare all outputs.")
    parser.add_argument("--seed", type=int, choices=SEEDS, default=SEEDS[0])
    args = parser.parse_args()
    report = verify(args.seed)
    result_path = RESULT_DIR / f"{report['run_id']}.json"
    log_path = LOG_DIR / f"{report['run_id']}.log"
    report["run_log"] = log_path.relative_to(REPO_ROOT).as_posix()
    _write_exclusive(result_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    _write_exclusive(
        log_path,
        "\n".join(
            [
                f"seed={report['seed']}",
                f"same_training_input={report['same_training_input']}",
                f"same_code={report['same_code']}",
                f"weight_evaluations_per_run={report['weight_evaluations_per_run']}",
                f"scenario_simulations_per_run={report['scenario_simulations_per_run']}",
                f"all_positions_metrics_and_best_values_match={report['all_positions_metrics_and_best_values_match']}",
                f"holdout_cases_used={report['holdout_cases_used']}",
            ]
        )
        + "\n",
    )
    print(
        json.dumps(
            {
                "report": result_path.relative_to(REPO_ROOT).as_posix(),
                "seed": args.seed,
                "repeatable": report["all_positions_metrics_and_best_values_match"],
            },
            ensure_ascii=False,
        )
    )
    if not report["all_positions_metrics_and_best_values_match"]:
        raise SystemExit("Repeated PSO run did not reproduce its positions and metrics.")


if __name__ == "__main__":
    main()
