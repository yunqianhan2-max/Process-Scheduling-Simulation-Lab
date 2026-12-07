import argparse
import hashlib
import json
import platform
import random
import subprocess
import sys
import time
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from .engine_bridge import A2EngineBridge, REPO_ROOT, TASK_DIR
from .grid_search import RESULT_DIR, _load_training_input, _sha256, _serialize_scene
from .metrics import evaluate_scene, fraction_record
from .pso_core import (
    PSOConfig,
    Particle,
    best_particle,
    expected_evaluations,
    initialize_swarm,
    record_evaluation,
    update_particle,
)


LOG_DIR = TASK_DIR / "logs"
SEEDS = (20261211, 20261212, 20261213, 20261214, 20261215)
CONFIG = PSOConfig()


def _file_version(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(REPO_ROOT).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(_sha256(path)))
    return digest.hexdigest()


def _git_value(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def _load_grid_baseline() -> tuple[Path, dict[str, Any]]:
    candidates = sorted(RESULT_DIR.glob("*_grid_primary.json"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        raise FileNotFoundError("Run and save the primary B3 grid search before PSO.")
    path = candidates[-1]
    result = json.loads(path.read_text(encoding="utf-8"))
    if result["input"]["holdout_cases_in_input"] is not False:
        raise ValueError("grid baseline contains holdout input")
    return path, result


def _mean(values: list[Fraction]) -> Fraction:
    if not values:
        raise ValueError("cannot average an empty list")
    return sum(values, Fraction(0, 1)) / len(values)


def _mean_j(evaluations: list[dict[str, Any]]) -> Fraction:
    return _mean([item["J"] for item in evaluations])


def _mean_components(evaluations: list[dict[str, Any]]) -> dict[str, Fraction]:
    return {
        "urgent_average_response": _mean(
            [item["urgent_average_response"] for item in evaluations]
        ),
        "all_average_turnaround": _mean(
            [item["all_average_turnaround"] for item in evaluations]
        ),
        "normal_max_continuous_wait": _mean(
            [Fraction(item["normal_max_continuous_wait"], 1) for item in evaluations]
        ),
    }


def _evaluate_candidate(
    case_by_id: dict[str, dict[str, Any]], engine_result: dict[str, Any]
) -> dict[str, Any]:
    scenes = []
    for raw_scene in engine_result["scenes"]:
        case = case_by_id.get(raw_scene["case_id"])
        if case is None:
            raise ValueError(f"A2 returned unknown training case {raw_scene['case_id']!r}")
        scenes.append(evaluate_scene(case, raw_scene["metrics"]))
    return {
        "weight": engine_result["weight"],
        "mean_J": _mean_j(scenes),
        "components": _mean_components(scenes),
        "scenes": scenes,
        "engine_version": engine_result["scenes"][0]["version"],
    }


def _serialized_candidate(index: int, particle: Particle, evaluation: dict[str, Any]) -> dict[str, Any]:
    return {
        "particle": index,
        "weight": particle.position,
        "velocity": particle.velocity,
        "engine_version": evaluation["engine_version"],
        "mean_J": fraction_record(evaluation["mean_J"]),
        "components": {
            key: fraction_record(value) for key, value in evaluation["components"].items()
        },
        "scenes": [_serialize_scene(scene) for scene in evaluation["scenes"]],
        "personal_best_weight": particle.best_position,
        "personal_best_J": fraction_record(particle.best_cost),
    }


def _best_record(particle: Particle, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "particle": particle.index,
        "weight": particle.best_position,
        "mean_J": fraction_record(particle.best_cost),
        "components": {
            key: fraction_record(value) for key, value in payload["components"].items()
        },
        "scenes": [_serialize_scene(scene) for scene in payload["scenes"]],
    }


def _code_paths() -> list[Path]:
    return [
        TASK_DIR / name
        for name in (
            "pso_core.py",
            "pso_search.py",
            "metrics.py",
            "engine_bridge.py",
            "engine_eval.cjs",
            "grid_search.py",
            "train_cases.json",
        )
    ] + [
        REPO_ROOT / "engine.js",
        REPO_ROOT / "src/b_sched/dispatch.py",
        REPO_ROOT / "src/b_sched/scoring.py",
        REPO_ROOT / "B_李欣洋/B1_评分规则与手算轨迹/scoring.py",
        REPO_ROOT / "B_李欣洋/B2_加权派发与久候保护/dispatch.py",
    ]


def _grid_baseline_record(path: Path, result: dict[str, Any]) -> dict[str, Any]:
    best = result["best_on_grid"]
    return {
        "result_file": path.relative_to(REPO_ROOT).as_posix(),
        "input_sha256": result["input"]["sha256"],
        "weight": best["weight"],
        "weight_text": best["weight_text"],
        "mean_J": best["mean_J"],
        "weight_evaluations": result["counts"]["weight_evaluations"],
        "scenario_simulations": result["counts"]["scenario_simulations"],
        "elapsed_seconds": result["elapsed_seconds"],
    }


def run_seed(seed: int) -> dict[str, Any]:
    if isinstance(seed, bool) or not isinstance(seed, int) or seed not in SEEDS:
        raise ValueError(f"seed must be one of {SEEDS}")
    CONFIG.validate()
    bundle = _load_training_input()
    grid_path, grid_result = _load_grid_baseline()
    if grid_result["input"]["sha256"] != _sha256(TASK_DIR / "train_cases.json"):
        raise ValueError("grid baseline was run with a different training input")
    cases = bundle["cases"]
    case_by_id = {case["id"]: case for case in cases}
    rng = random.Random(seed)
    particles = initialize_swarm(rng, CONFIG)
    best_payloads: dict[int, dict[str, Any]] = {}
    history: list[dict[str, Any]] = []
    evaluation_count = 0
    started = time.perf_counter()

    with A2EngineBridge() as engine:
        for iteration in range(CONFIG.update_rounds + 1):
            round_started = time.perf_counter()
            raw_batch = engine.evaluate_many([particle.position for particle in particles])
            if len(raw_batch) != CONFIG.particle_count:
                raise RuntimeError("A2 returned an unexpected particle batch size")
            updated_particles: list[Particle] = []
            output_particles: list[dict[str, Any]] = []
            for particle, raw_result in zip(particles, raw_batch, strict=True):
                if raw_result["weight"] != particle.position:
                    raise RuntimeError("A2 returned particle results in an unexpected order")
                evaluation = _evaluate_candidate(case_by_id, raw_result)
                evaluation_count += 1
                improved = record_evaluation(particle, evaluation["mean_J"])
                if (
                    improved.best_cost != particle.best_cost
                    or improved.best_position != particle.best_position
                ):
                    best_payloads[particle.index] = evaluation
                updated_particles.append(improved)
                output_particles.append(_serialized_candidate(particle.index, improved, evaluation))
            particles = updated_particles
            current_best = best_particle(particles)
            current_payload = best_payloads[current_best.index]
            if iteration < CONFIG.update_rounds:
                global_best_position = current_best.best_position
                particles = [
                    update_particle(particle, global_best_position, rng, CONFIG)
                    for particle in particles
                ]
            round_elapsed = time.perf_counter() - round_started
            history.append(
                {
                    "iteration": iteration,
                    "updates_completed": iteration,
                    "global_best": _best_record(current_best, current_payload),
                    "particles": output_particles,
                    "round_counts": {
                        "weight_evaluations": CONFIG.particle_count,
                        "scenario_simulations": CONFIG.particle_count * len(cases),
                    },
                    "cumulative_counts": {
                        "weight_evaluations": evaluation_count,
                        "scenario_simulations": evaluation_count * len(cases),
                    },
                    "round_elapsed_seconds": round_elapsed,
                    "cumulative_elapsed_seconds": time.perf_counter() - started,
                }
            )

    elapsed = time.perf_counter() - started
    global_best = best_particle(particles)
    best_payload = best_payloads[global_best.index]
    expected_count = expected_evaluations(CONFIG)
    if evaluation_count != expected_count:
        raise RuntimeError(f"expected {expected_count} weight evaluations, got {evaluation_count}")

    source_path = REPO_ROOT / Path(bundle["source_file"])
    node_version = subprocess.run(
        ["node", "--version"], cwd=REPO_ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()
    grid_best = grid_result["best_on_grid"]
    grid_cost = Fraction(grid_best["mean_J"]["numerator"], grid_best["mean_J"]["denominator"])
    delta = global_best.best_cost - grid_cost
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + f"_pso_seed_{seed}"
    git_status = _git_value("status", "--porcelain") or ""
    result = {
        "schema_version": 1,
        "experiment": "B3_particle_swarm",
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "input": {
            "file": (TASK_DIR / "train_cases.json").relative_to(REPO_ROOT).as_posix(),
            "sha256": _sha256(TASK_DIR / "train_cases.json"),
            "source_file": bundle["source_file"],
            "source_sha256": bundle["source_sha256"],
            "source_file_current_sha256": _sha256(source_path),
            "training_seed": bundle["train_seed"],
            "case_ids": [case["id"] for case in cases],
            "holdout_cases_in_input": False,
        },
        "configuration": {
            "method": "global_best_particle_swarm",
            "particle_count": CONFIG.particle_count,
            "update_rounds_after_initial_evaluation": CONFIG.update_rounds,
            "population_evaluations": CONFIG.update_rounds + 1,
            "position_initialization": "uniform on [0,1], draw from random.Random(seed)",
            "velocity_initialization": "uniform on [-0.2,0.2], immediately after each position draw",
            "velocity_formula": "v = 0.7*v + 1.5*r1*(pbest-x) + 1.5*r2*(gbest-x)",
            "position_update": "x = x + v",
            "boundary_handling": "clip position to [0,1] and set velocity to 0 when crossed",
            "velocity_clamp": None,
            "random_draw_order": "particle index order; r1 then r2 for each particle; synchronous gbest per generation",
            "personal_best_tie_break": "exact rational J, then smaller evaluated weight",
            "global_best_tie_break": "exact rational J, then smaller evaluated weight, then particle index",
            "quantum_tick": bundle["model"]["quantum_tick"],
            "protection": True,
            "reference_wait_tick": bundle["model"]["ref_wait_tick"],
            "protection_threshold_tick": bundle["model"]["protect_cw_threshold_tick"],
            "objective": "0.5*urgent_avg_response + 0.3*all_avg_turnaround + 0.2*normal_max_continuous_wait",
            "scenario_aggregation": "equal mean of the four per-scene J values",
            "duplicate_positions": "evaluated and counted each time; no caching",
        },
        "counts": {
            "weight_evaluations": evaluation_count,
            "scenario_simulations": evaluation_count * len(cases),
        },
        "elapsed_seconds": elapsed,
        "grid_comparison": {
            **_grid_baseline_record(grid_path, grid_result),
            "pso_minus_grid_mean_J": fraction_record(delta),
            "pso_matches_or_beats_grid": delta <= 0,
        },
        "best_on_training": _best_record(global_best, best_payload),
        "history": history,
        "environment": {
            "python": platform.python_version(),
            "node": node_version,
            "a2_engine": history[0]["particles"][0]["engine_version"],
            "git_commit": _git_value("rev-parse", "HEAD"),
            "git_worktree_dirty": bool(git_status),
            "code_sha256": _file_version(_code_paths()),
        },
    }
    return result


def _write_exclusive(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def save_seed_run(result: dict[str, Any], label: str | None = None) -> tuple[Path, Path]:
    run_id = result["run_id"]
    if label:
        run_id = f"{run_id}_{label}"
    result_path = RESULT_DIR / f"{run_id}.json"
    log_path = LOG_DIR / f"{run_id}.log"
    result["run_id"] = run_id
    result["run_log"] = log_path.relative_to(REPO_ROOT).as_posix()
    lines = [
        f"run_id={run_id}",
        f"seed={result['seed']}",
        f"input_sha256={result['input']['sha256']}",
        f"training_cases={','.join(result['input']['case_ids'])}",
        f"training_seed={result['input']['training_seed']}",
        f"configuration={json.dumps(result['configuration'], ensure_ascii=False, sort_keys=True)}",
    ]
    for generation in result["history"]:
        best = generation["global_best"]
        counts = generation["round_counts"]
        lines.append(
            f"iteration={generation['iteration']:02d} best_w={best['weight']:.12g} "
            f"best_J={best['mean_J']['display']} exact={best['mean_J']['numerator']}/{best['mean_J']['denominator']} "
            f"weight_evaluations={counts['weight_evaluations']} "
            f"scenario_simulations={counts['scenario_simulations']} "
            f"round_elapsed_seconds={generation['round_elapsed_seconds']:.9f} "
            f"cumulative_elapsed_seconds={generation['cumulative_elapsed_seconds']:.9f}"
        )
    lines.extend(
        [
            f"weight_evaluations={result['counts']['weight_evaluations']}",
            f"scenario_simulations={result['counts']['scenario_simulations']}",
            f"elapsed_seconds={result['elapsed_seconds']:.9f}",
            f"best_weight={result['best_on_training']['weight']:.12g}",
            f"best_mean_J={result['best_on_training']['mean_J']['display']}",
            f"grid_best_weight={result['grid_comparison']['weight_text']}",
            f"grid_best_J={result['grid_comparison']['mean_J']['display']}",
            f"pso_matches_or_beats_grid={result['grid_comparison']['pso_matches_or_beats_grid']}",
        ]
    )
    _write_exclusive(result_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    _write_exclusive(log_path, "\n".join(lines) + "\n")
    return result_path, log_path


def _summary_record(path: Path, result: dict[str, Any]) -> dict[str, Any]:
    best = result["best_on_training"]
    return {
        "seed": result["seed"],
        "result_file": path.relative_to(REPO_ROOT).as_posix(),
        "weight": best["weight"],
        "mean_J": best["mean_J"],
        "elapsed_seconds": result["elapsed_seconds"],
        "weight_evaluations": result["counts"]["weight_evaluations"],
        "scenario_simulations": result["counts"]["scenario_simulations"],
        "matches_or_beats_grid": result["grid_comparison"]["pso_matches_or_beats_grid"],
    }


def run_all_seeds() -> dict[str, Any]:
    started = time.perf_counter()
    runs = [run_seed(seed) for seed in SEEDS]
    elapsed = time.perf_counter() - started
    saved = [save_seed_run(result) for result in runs]
    return _build_summary(runs, [pair[0] for pair in saved], elapsed)


def _build_summary(
    runs: list[dict[str, Any]], paths: list[Path], orchestration_seconds: float | None
) -> dict[str, Any]:
    if [result["seed"] for result in runs] != list(SEEDS):
        raise ValueError("summary requires one saved run for each fixed seed, in order")
    baseline_path, baseline = _load_grid_baseline()
    best_candidates = [
        (
            Fraction(result["best_on_training"]["mean_J"]["numerator"], result["best_on_training"]["mean_J"]["denominator"]),
            result["best_on_training"]["weight"],
            result["seed"],
            result,
        )
        for result in runs
    ]
    best_cost, best_weight, best_seed, best_run = min(best_candidates, key=lambda item: (item[0], item[1], item[2]))
    seed_costs = [item[0] for item in best_candidates]
    mean_seed_best = _mean(seed_costs)
    grid_best = baseline["best_on_grid"]
    grid_cost = Fraction(grid_best["mean_J"]["numerator"], grid_best["mean_J"]["denominator"])
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "_pso_summary"
    return {
        "schema_version": 1,
        "experiment": "B3_particle_swarm_summary",
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "seeds": list(SEEDS),
        "grid_baseline": _grid_baseline_record(baseline_path, baseline),
        "counts": {
            "seed_runs": len(runs),
            "weight_evaluations": sum(item["counts"]["weight_evaluations"] for item in runs),
            "scenario_simulations": sum(item["counts"]["scenario_simulations"] for item in runs),
        },
        "sum_of_seed_search_seconds": sum(item["elapsed_seconds"] for item in runs),
        "orchestration_seconds_excluding_result_file_writes": orchestration_seconds,
        "per_seed": [_summary_record(path, result) for path, result in zip(paths, runs, strict=True)],
        "pso_best_across_all_seeds": {
            "seed": best_seed,
            "weight": best_weight,
            "mean_J": fraction_record(best_cost),
            "components": best_run["best_on_training"]["components"],
            "scenes": best_run["best_on_training"]["scenes"],
        },
        "mean_of_five_seed_best_J": fraction_record(mean_seed_best),
        "seeds_matching_or_beating_grid": sum(cost <= grid_cost for cost in seed_costs),
        "pso_minus_grid_best_J": fraction_record(best_cost - grid_cost),
        "holdout_cases_used": False,
    }


def summarize_saved_seed_runs() -> dict[str, Any]:
    paths = []
    runs = []
    for seed in SEEDS:
        candidates = [
            path
            for path in RESULT_DIR.glob(f"*_pso_seed_{seed}.json")
            if "repeat" not in path.stem
        ]
        if not candidates:
            raise FileNotFoundError(f"No saved primary PSO result for seed {seed}")
        path = max(candidates, key=lambda item: item.stat().st_mtime)
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("seed") != seed:
            raise ValueError(f"saved PSO result does not match seed {seed}")
        paths.append(path)
        runs.append(result)
    return _build_summary(runs, paths, None)


def save_summary(summary: dict[str, Any]) -> tuple[Path, Path]:
    result_path = RESULT_DIR / f"{summary['run_id']}.json"
    log_path = LOG_DIR / f"{summary['run_id']}.log"
    summary["run_log"] = log_path.relative_to(REPO_ROOT).as_posix()
    lines = [
        f"seeds={','.join(map(str, summary['seeds']))}",
        f"weight_evaluations={summary['counts']['weight_evaluations']}",
        f"scenario_simulations={summary['counts']['scenario_simulations']}",
        f"sum_of_seed_search_seconds={summary['sum_of_seed_search_seconds']:.9f}",
        f"grid_best_w={summary['grid_baseline']['weight_text']} grid_best_J={summary['grid_baseline']['mean_J']['display']}",
        f"pso_best_seed={summary['pso_best_across_all_seeds']['seed']} pso_best_w={summary['pso_best_across_all_seeds']['weight']:.12g}",
        f"pso_best_J={summary['pso_best_across_all_seeds']['mean_J']['display']}",
        f"mean_of_five_seed_best_J={summary['mean_of_five_seed_best_J']['display']}",
        f"seeds_matching_or_beating_grid={summary['seeds_matching_or_beating_grid']}",
        f"holdout_cases_used={summary['holdout_cases_used']}",
    ]
    _write_exclusive(result_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    _write_exclusive(log_path, "\n".join(lines) + "\n")
    return result_path, log_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run B3 PSO with the five fixed project seeds.")
    parser.add_argument("--seed", type=int, choices=SEEDS, help="run one approved seed instead of all five")
    parser.add_argument("--summary-only", action="store_true", help="assemble a summary from saved seed results")
    args = parser.parse_args()
    if args.seed is not None and args.summary_only:
        parser.error("--seed and --summary-only cannot be used together")
    if args.summary_only:
        summary = summarize_saved_seed_runs()
        result_path, log_path = save_summary(summary)
        print(
            json.dumps(
                {
                    "summary": result_path.relative_to(REPO_ROOT).as_posix(),
                    "log": log_path.relative_to(REPO_ROOT).as_posix(),
                    "best_weight": summary["pso_best_across_all_seeds"]["weight"],
                    "best_J": summary["pso_best_across_all_seeds"]["mean_J"]["display"],
                },
                ensure_ascii=False,
            )
        )
        return
    if args.seed is not None:
        result = run_seed(args.seed)
        result_path, log_path = save_seed_run(result)
        print(
            json.dumps(
                {
                    "result": result_path.relative_to(REPO_ROOT).as_posix(),
                    "log": log_path.relative_to(REPO_ROOT).as_posix(),
                    "seed": args.seed,
                    "best_weight": result["best_on_training"]["weight"],
                    "best_J": result["best_on_training"]["mean_J"]["display"],
                },
                ensure_ascii=False,
            )
        )
        return

    summary = run_all_seeds()
    result_path, log_path = save_summary(summary)
    print(
        json.dumps(
            {
                "summary": result_path.relative_to(REPO_ROOT).as_posix(),
                "log": log_path.relative_to(REPO_ROOT).as_posix(),
                "best_weight": summary["pso_best_across_all_seeds"]["weight"],
                "best_J": summary["pso_best_across_all_seeds"]["mean_J"]["display"],
                "scenario_simulations": summary["counts"]["scenario_simulations"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
