from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any


DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(os.environ.get("B4_REPO_ROOT", DEFAULT_REPO_ROOT)).resolve()
TASK_DIR = REPO_ROOT / "B_李欣洋" / "B4_冻结权重与交接配置"
B3_DIR = REPO_ROOT / "B_李欣洋" / "B3_粒子群与网格校核"
PSO_SUMMARY = B3_DIR / "results" / "20261205T094936714157Z_pso_summary.json"
TRAIN_CASES = B3_DIR / "train_cases.json"
EXPECTED_SEEDS = (20261211, 20261212, 20261213, 20261214, 20261215)
FROZEN_VERSION = "B4-20261206-PSO-20261212"
OBJECTIVE = (
    "0.5*urgent_avg_response + 0.3*all_avg_turnaround "
    "+ 0.2*normal_max_continuous_wait"
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return value


def _fraction(value: dict[str, Any]) -> Fraction:
    numerator = value.get("numerator")
    denominator = value.get("denominator")
    if isinstance(numerator, bool) or not isinstance(numerator, int):
        raise ValueError("objective numerator must be an integer")
    if isinstance(denominator, bool) or not isinstance(denominator, int) or denominator <= 0:
        raise ValueError("objective denominator must be a positive integer")
    return Fraction(numerator, denominator)


def _fraction_record(value: Fraction) -> dict[str, Any]:
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
        "decimal": float(value),
        "display": f"{float(value):.4f}",
    }


def _repo_relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _git_value(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _load_training_bundle() -> tuple[dict[str, Any], str]:
    bundle = _read_json(TRAIN_CASES)
    cases = bundle.get("cases")
    if not isinstance(cases, list) or len(cases) != 4:
        raise ValueError("B3 input must contain exactly four training cases")
    if any(case.get("use") != "train" or not case.get("id", "").startswith("T_") for case in cases):
        raise ValueError("B4 may read only the four T_* training cases")
    if any(case.get("seed") != bundle.get("train_seed") for case in cases):
        raise ValueError("training case seed does not match the recorded seed")
    source_path = REPO_ROOT / Path(bundle["source_file"])
    if _sha256(source_path) != bundle.get("source_sha256"):
        raise ValueError("C1 training source changed after the B3 copy was made")
    return bundle, _sha256(TRAIN_CASES)


def _a5_case_input(bundle: dict[str, Any]) -> dict[str, Any]:
    case = next(item for item in bundle["cases"] if item["id"] == "T_mixed")
    return {
        "case_id": case["id"],
        "use": "train",
        "training_seed": bundle["train_seed"],
        "source_file": _repo_relative(TRAIN_CASES),
        "source_sha256": _sha256(TRAIN_CASES),
        "processes": [
            {
                "id": process["pid"],
                "arrival": process["arrival"],
                "urgent": process["urgency"],
                "bursts": process["burst"],
            }
            for process in case["processes"]
        ],
    }


def _candidate_record(
    seed: int, iteration: int, particle: dict[str, Any]
) -> dict[str, Any]:
    weight = particle.get("weight")
    if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight):
        raise ValueError("PSO evaluation contains a non-finite weight")
    if not 0.0 <= weight <= 1.0:
        raise ValueError("PSO evaluation contains a weight outside [0, 1]")
    metrics = particle.get("components")
    required = {
        "urgent_average_response",
        "all_average_turnaround",
        "normal_max_continuous_wait",
    }
    if not isinstance(metrics, dict) or set(metrics) != required:
        raise ValueError("PSO evaluation is missing one or more J components")
    return {
        "seed": seed,
        "iteration": iteration,
        "particle": particle["particle"],
        "weight": float(weight),
        "mean_J": particle["mean_J"],
        "cost": _fraction(particle["mean_J"]),
        "components": metrics,
        "scenes": particle.get("scenes", []),
    }


def _load_pso_candidates(
    summary: dict[str, Any], training_sha256: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    if summary.get("seeds") != list(EXPECTED_SEEDS):
        raise ValueError("B3 summary does not contain the five fixed seeds")
    if summary.get("counts") != {
        "seed_runs": 5,
        "weight_evaluations": 1260,
        "scenario_simulations": 5040,
    }:
        raise ValueError("B3 summary counts do not match the fixed PSO run plan")
    if len(summary.get("per_seed", [])) != len(EXPECTED_SEEDS):
        raise ValueError("B3 summary must contain one result for each fixed seed")

    all_candidates: list[dict[str, Any]] = []
    seed_records: list[dict[str, Any]] = []
    source_records: list[dict[str, Any]] = []
    for seed_summary in summary["per_seed"]:
        path = REPO_ROOT / Path(seed_summary["result_file"])
        result = _read_json(path)
        seed = seed_summary.get("seed")
        if seed not in EXPECTED_SEEDS or result.get("seed") != seed:
            raise ValueError("PSO seed result does not match the summary")
        if result.get("input", {}).get("sha256") != training_sha256:
            raise ValueError("PSO result uses a different training input")
        if result.get("input", {}).get("holdout_cases_in_input") is not False:
            raise ValueError("PSO result includes a holdout case")
        if result.get("input", {}).get("case_ids") != [
            "T_mixed", "T_burst", "T_io", "T_pressure"
        ]:
            raise ValueError("PSO result case list differs from the B3 training set")
        configuration = result.get("configuration", {})
        if (
            configuration.get("particle_count") != 12
            or configuration.get("update_rounds_after_initial_evaluation") != 20
            or configuration.get("population_evaluations") != 21
        ):
            raise ValueError("PSO result does not use the agreed 12-particle, 20-round plan")
        if result.get("counts") != {"weight_evaluations": 252, "scenario_simulations": 1008}:
            raise ValueError("PSO result counts do not match the agreed run plan")
        history = result.get("history")
        if not isinstance(history, list) or len(history) != 21:
            raise ValueError("PSO result must preserve all 21 evaluated populations")

        seed_candidates: list[dict[str, Any]] = []
        for expected_iteration, round_record in enumerate(history):
            if round_record.get("iteration") != expected_iteration:
                raise ValueError("PSO iteration numbering is incomplete or out of order")
            particles = round_record.get("particles")
            if not isinstance(particles, list) or len(particles) != 12:
                raise ValueError("PSO iteration does not contain 12 evaluated particles")
            for particle in particles:
                candidate = _candidate_record(seed, expected_iteration, particle)
                seed_candidates.append(candidate)
                all_candidates.append(candidate)

        seed_best = min(seed_candidates, key=lambda item: (item["cost"], item["weight"]))
        reported_best = result.get("best_on_training", {})
        if (
            _fraction(reported_best.get("mean_J", {})) != seed_best["cost"]
            or reported_best.get("weight") != seed_best["weight"]
        ):
            raise ValueError("PSO best record does not match the saved particle evaluations")
        if seed_summary.get("weight") != seed_best["weight"]:
            raise ValueError("PSO summary weight differs from the full saved search")
        if _fraction(seed_summary.get("mean_J", {})) != seed_best["cost"]:
            raise ValueError("PSO summary cost differs from the full saved search")
        seed_records.append(
            {
                "seed": seed,
                "result_file": seed_summary["result_file"],
                "result_sha256": _sha256(path),
                "weight": seed_best["weight"],
                "mean_J": _fraction_record(seed_best["cost"]),
                "weight_evaluations": result["counts"]["weight_evaluations"],
                "scenario_simulations": result["counts"]["scenario_simulations"],
                "elapsed_seconds": result["elapsed_seconds"],
            }
        )
        source_records.append(
            {
                "seed": seed,
                "git_commit": result.get("environment", {}).get("git_commit"),
                "code_sha256": result.get("environment", {}).get("code_sha256"),
                "engine_version": result.get("environment", {}).get("a2_engine"),
            }
        )
    if len(all_candidates) != 1260:
        raise ValueError("expected 1,260 saved PSO evaluations")
    return all_candidates, seed_records, source_records


def build_record() -> tuple[dict[str, Any], dict[str, Any], str]:
    bundle, training_sha256 = _load_training_bundle()
    a5_case = _a5_case_input(bundle)
    a5_case_text = json.dumps(a5_case, ensure_ascii=False, indent=2) + "\n"
    a5_case_sha256 = hashlib.sha256(a5_case_text.encode("utf-8")).hexdigest()
    summary = _read_json(PSO_SUMMARY)
    if summary.get("experiment") != "B3_particle_swarm_summary":
        raise ValueError("unexpected B3 summary file")
    if summary.get("holdout_cases_used") is not False:
        raise ValueError("B3 summary reports use of holdout cases")

    candidates, seed_records, source_records = _load_pso_candidates(summary, training_sha256)
    if len({item["code_sha256"] for item in source_records}) != 1:
        raise ValueError("the five PSO seeds do not share one source-code hash")
    if len({item["engine_version"] for item in source_records}) != 1:
        raise ValueError("the five PSO seeds do not share one A2 engine version")
    best_cost = min(candidate["cost"] for candidate in candidates)
    tied_candidates = [candidate for candidate in candidates if candidate["cost"] == best_cost]
    selected = min(tied_candidates, key=lambda item: item["weight"])

    grid_path = REPO_ROOT / Path(summary["grid_baseline"]["result_file"])
    grid = _read_json(grid_path)
    if grid.get("experiment") != "B3_grid_search":
        raise ValueError("unexpected grid result file")
    if grid.get("input", {}).get("sha256") != training_sha256:
        raise ValueError("grid result uses a different training input")
    if grid.get("input", {}).get("holdout_cases_in_input") is not False:
        raise ValueError("grid result includes a holdout case")
    grid_configuration = grid.get("configuration", {})
    if (
        grid_configuration.get("weight_start") != 0.0
        or grid_configuration.get("weight_stop") != 1.0
        or grid_configuration.get("step") != 0.05
        or grid_configuration.get("points") != 21
    ):
        raise ValueError("grid result does not use the agreed 0 to 1 range and 0.05 step")
    if len(grid.get("evaluations", [])) != 21:
        raise ValueError("grid result must contain all 21 evaluated weights")
    grid_candidates = []
    for entry in grid["evaluations"]:
        weight = entry.get("weight")
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight):
            raise ValueError("grid result contains a non-finite weight")
        if not 0.0 <= weight <= 1.0:
            raise ValueError("grid result contains a weight outside [0, 1]")
        grid_candidates.append((_fraction(entry["mean_J"]), float(weight)))
    expected_grid = {Decimal("0.05") * index for index in range(21)}
    if {Decimal(str(weight)) for _, weight in grid_candidates} != expected_grid:
        raise ValueError("grid result does not contain every agreed weight")
    grid_best_cost = min(item[0] for item in grid_candidates)
    grid_ties = [item for item in grid_candidates if item[0] == grid_best_cost]
    grid_selected_weight = min(item[1] for item in grid_ties)
    if grid_best_cost != best_cost:
        raise ValueError("PSO and grid search do not share the same minimum training cost")

    selected_config = {"weight": selected["weight"], "version": FROZEN_VERSION}
    config_text = json.dumps(selected_config, ensure_ascii=False, indent=2) + "\n"
    config_sha256 = hashlib.sha256(config_text.encode("utf-8")).hexdigest()
    local_replay_paths = sorted(
        (TASK_DIR / "results").glob("*_T_mixed_local_replay.json"),
        key=lambda path: path.stat().st_mtime,
    )
    local_replay_record: dict[str, Any] = {"status": "not_run"}
    if local_replay_paths:
        local_replay_path = local_replay_paths[-1]
        local_replay = _read_json(local_replay_path)
        if (
            local_replay.get("configuration", {}).get("weight") != selected_config["weight"]
            or local_replay.get("configuration", {}).get("version") != selected_config["version"]
            or local_replay.get("checks", {}).get("input_matches_b3_training_case") is not True
        ):
            raise ValueError("latest B4 local replay does not match the frozen config and training input")
        log_path = TASK_DIR / "logs" / f"{local_replay['run_id']}.log"
        local_replay_record = {
            "status": "passed" if local_replay.get("checks", {}).get("matches_b3_per_process_result") is True else "failed",
            "run_id": local_replay["run_id"],
            "case_id": local_replay["case_id"],
            "result_file": _repo_relative(local_replay_path),
            "result_sha256": _sha256(local_replay_path),
            "log_file": _repo_relative(log_path),
            "log_sha256": _sha256(log_path),
        }
    timestamp = datetime.now(timezone.utc)
    run_id = timestamp.strftime("%Y%m%dT%H%M%S%fZ") + "_freeze"
    run_log = _repo_relative(TASK_DIR / "logs" / f"{run_id}.log")
    component_names = (
        "urgent_average_response",
        "all_average_turnaround",
        "normal_max_continuous_wait",
    )
    selected_components = {name: selected["components"][name] for name in component_names}
    pso_seconds = sum(item["elapsed_seconds"] for item in seed_records)
    result = {
        "schema_version": 1,
        "experiment": "B4_frozen_weight_handoff",
        "run_id": run_id,
        "timestamp_utc": timestamp.isoformat(),
        "run_log": run_log,
        "frozen_config": {
            "file": _repo_relative(TASK_DIR / "frozen_config.json"),
            "sha256": config_sha256,
            **selected_config,
        },
        "selection": {
            "rule": "在五个固定种子的全部 PSO 实际评估中取训练代价最低者；代价相同时取较小权重。",
            "candidate_count": len(candidates),
            "evaluations_at_minimum_cost": len(tied_candidates),
            "weight_bounds": [0.0, 1.0],
            "selected_candidate": {
                "seed": selected["seed"],
                "iteration": selected["iteration"],
                "particle": selected["particle"],
                "weight": selected["weight"],
                "mean_J": _fraction_record(best_cost),
                "components": selected_components,
                "scenes": selected["scenes"],
            },
            "grid_comparison": {
                "best_weight": grid_selected_weight,
                "best_mean_J": _fraction_record(grid_best_cost),
                "minimum_cost_tied_weights": len(grid_ties),
                "evaluations": grid["counts"]["weight_evaluations"],
                "scenario_simulations": grid["counts"]["scenario_simulations"],
                "elapsed_seconds": grid["elapsed_seconds"],
            },
        },
        "training": {
            "file": _repo_relative(TRAIN_CASES),
            "sha256": training_sha256,
            "source_file": bundle["source_file"],
            "source_sha256": bundle["source_sha256"],
            "training_seed": bundle["train_seed"],
            "case_ids": [case["id"] for case in bundle["cases"]],
            "holdout_cases_used": False,
        },
        "objective": {
            "formula": OBJECTIVE,
            "aggregation": "four training-scene J values averaged equally",
            "mean_J": _fraction_record(best_cost),
            "components": selected_components,
        },
        "pso": {
            "summary_file": _repo_relative(PSO_SUMMARY),
            "summary_sha256": _sha256(PSO_SUMMARY),
            "seeds": list(EXPECTED_SEEDS),
            "particle_count": 12,
            "update_rounds": 20,
            "evaluations_per_seed": 252,
            "scenario_simulations_per_seed": 1008,
            "total_weight_evaluations": len(candidates),
            "total_scenario_simulations": len(candidates) * 4,
            "sum_of_seed_search_seconds": pso_seconds,
            "orchestration_seconds_excluding_result_writes": summary[
                "orchestration_seconds_excluding_result_file_writes"
            ],
            "per_seed": seed_records,
        },
        "grid": {
            "result_file": _repo_relative(grid_path),
            "result_sha256": _sha256(grid_path),
            "weight_range": [0.0, 1.0],
            "step": 0.05,
            "per_search_weight_evaluations": grid["counts"]["weight_evaluations"],
            "scenario_simulations": grid["counts"]["scenario_simulations"],
            "elapsed_seconds": grid["elapsed_seconds"],
        },
        "source_version": {
            "engine_version": source_records[0]["engine_version"],
            "b3_result_versions": source_records,
        },
        "checks": {
            "training_only": True,
            "all_weights_within_bounds": True,
            "selected_weight_was_actually_evaluated": True,
            "equal_cost_tie_resolved_to_smallest_weight": True,
            "all_three_objective_components_present": True,
            "grid_and_pso_minimum_cost_match": True,
            "frozen_config_matches_a5_import_fields": True,
        },
        "b_group_local_replay": local_replay_record,
        "receiver_replay": {
            "status": "pending",
            "required_case": "T_mixed",
            "input_file": _repo_relative(TASK_DIR / "T_mixed_a5_input.json"),
            "input_sha256": a5_case_sha256,
            "recipients": [
                {"name": "韩云倩", "status": "待接收者复跑确认"},
                {"name": "何欣忆", "status": "待接收者复跑确认"},
            ],
        },
    }
    return selected_config, result, a5_case_text


def _write(path: Path, text: str, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if overwrite else "x"
    with path.open(mode, encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze the B4 weight from saved B3 training results.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the generated configuration and record if they already exist",
    )
    args = parser.parse_args()

    config, record, a5_case_text = build_record()
    config_text = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    record_text = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    config_path = TASK_DIR / "frozen_config.json"
    record_path = TASK_DIR / "freeze_record.json"
    a5_case_path = TASK_DIR / "T_mixed_a5_input.json"
    log_path = REPO_ROOT / Path(record["run_log"])

    _write(config_path, config_text, args.overwrite)
    _write(record_path, record_text, args.overwrite)
    _write(a5_case_path, a5_case_text, args.overwrite)
    log_lines = [
        f"run_id={record['run_id']}",
        f"configuration={_repo_relative(config_path)}",
        f"record={_repo_relative(record_path)}",
        f"a5_replay_input={_repo_relative(a5_case_path)}",
        f"frozen_weight={config['weight']:.17g}",
        f"version={config['version']}",
        f"training_J={record['objective']['mean_J']['numerator']}/{record['objective']['mean_J']['denominator']}",
        f"pso_evaluations={record['pso']['total_weight_evaluations']}",
        f"pso_simulations={record['pso']['total_scenario_simulations']}",
        f"grid_weight={record['selection']['grid_comparison']['best_weight']:.2f}",
        f"receiver_replay={record['receiver_replay']['status']}",
    ]
    _write(log_path, "\n".join(log_lines) + "\n", False)
    print("\n".join(log_lines))
    print(f"log={_repo_relative(log_path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
