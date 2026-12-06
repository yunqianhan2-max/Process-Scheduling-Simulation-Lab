from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from B_李欣洋.B1_评分规则与手算轨迹.scoring import (
    _validate_weight,
    score_components,
)


PROTECTION_THRESHOLD_TICKS = 8


@dataclass(frozen=True)
class _Candidate:
    id: str
    urgent: int
    ready_since: int
    ready_total: int
    ready_streak: int


def _nonnegative_tick(candidate: Mapping[str, Any], field: str) -> int:
    if field not in candidate:
        raise ValueError(f"candidate is missing required field {field!r}")
    value = candidate[field]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"candidate field {field!r} must be a non-negative integer tick")
    return value


def _read_candidates(candidates: Iterable[Mapping[str, Any]]) -> tuple[_Candidate, ...]:
    if isinstance(candidates, (Mapping, str, bytes)):
        raise ValueError("candidates must be an iterable of candidate mappings")

    try:
        entries = tuple(candidates)
    except TypeError as exc:
        raise ValueError("candidates must be an iterable of candidate mappings") from exc

    parsed: list[_Candidate] = []
    seen_ids: set[str] = set()
    for index, candidate in enumerate(entries):
        if not isinstance(candidate, Mapping):
            raise ValueError(f"candidate at index {index} must be a mapping")

        process_id = candidate.get("id")
        if not isinstance(process_id, str) or not process_id:
            raise ValueError("candidate field 'id' must be a non-empty string")
        if process_id in seen_ids:
            raise ValueError(f"duplicate candidate id: {process_id!r}")
        seen_ids.add(process_id)

        urgent = candidate.get("urgent")
        if isinstance(urgent, bool) or not isinstance(urgent, int) or urgent not in (0, 1):
            raise ValueError("candidate field 'urgent' must be the integer 0 or 1")

        parsed.append(
            _Candidate(
                id=process_id,
                urgent=urgent,
                ready_since=_nonnegative_tick(candidate, "readySince"),
                ready_total=_nonnegative_tick(candidate, "readyTotal"),
                ready_streak=_nonnegative_tick(candidate, "readyStreak"),
            )
        )

    return tuple(parsed)


def _read_config(config: Mapping[str, Any]) -> tuple[float, bool]:
    if not isinstance(config, Mapping):
        raise ValueError("config must be a mapping containing 'weight'")
    if "weight" not in config:
        raise ValueError("config must contain 'weight'")

    weight = _validate_weight(config["weight"])

    protection = config.get("protection", True)
    if not isinstance(protection, bool):
        raise ValueError("config field 'protection' must be a boolean")
    return weight, protection


def choose_weighted(
    candidates: Iterable[Mapping[str, Any]], config: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Return an A1-shaped decision, or ``None`` when no process is ready."""
    ready = _read_candidates(candidates)
    if not ready:
        return None

    weight, protection_enabled = _read_config(config)

    scores: dict[str, float] = {}
    parts: dict[str, dict[str, float]] = {}
    for candidate in ready:
        urgent_part, wait_part = score_components(
            candidate.urgent, candidate.ready_total, weight
        )
        parts[candidate.id] = {"urgent": urgent_part, "wait": wait_part}
        scores[candidate.id] = urgent_part + wait_part

    protected = tuple(
        candidate
        for candidate in ready
        if protection_enabled
        and candidate.ready_streak >= PROTECTION_THRESHOLD_TICKS
    )

    if protected:
        winner = min(
            protected,
            key=lambda candidate: (
                -candidate.ready_streak,
                candidate.ready_since,
                candidate.id,
            ),
        )
        reason = "protection"
    else:
        winner = min(
            ready,
            key=lambda candidate: (
                -scores[candidate.id],
                candidate.ready_since,
                candidate.id,
            ),
        )
        reason = "highestScore"

    return {
        "selected": winner.id,
        "reason": reason,
        "scores": scores,
        "parts": parts,
        "protectedIds": [candidate.id for candidate in protected],
    }
