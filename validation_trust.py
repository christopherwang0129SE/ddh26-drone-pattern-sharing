"""Module 2: Integrity validation, quarantine/rejection flagging, and trust scoring.

Evaluates incoming reports for required fields, valid types, logical consistency,
and timestamp sanity. Produces an explicit decision: accepted, quarantine, or rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

DecisionStatus = Literal["accepted", "quarantine", "rejected"]

ALLOWED_OBSERVATION_TYPES = {"drone", "unknown", "possible_bird"}
ALLOWED_CONFIDENCE_LEVELS = {"low", "medium", "high"}
ALLOWED_ALTITUDE_BANDS = {"low", "medium", "high", "unknown"}
ALLOWED_SOURCES = {"manual", "sensor"}

CONFIDENCE_WEIGHTS = {
    "low": 0.35,
    "medium": 0.65,
    "high": 0.90,
}


@dataclass
class ValidationResult:
    """Outcome of integrity checks for a single incoming report."""

    status: DecisionStatus
    flagged: bool
    reasons: list[str]
    trust_score: float
    parsed_timestamp: datetime | None


def parse_and_check_timestamp(raw_ts: str, now_utc: datetime) -> tuple[datetime | None, list[str]]:
    """Parse ISO-8601 timestamp and flag missing, malformed, future, or stale values."""
    reasons: list[str] = []
    if not raw_ts or not isinstance(raw_ts, str):
        return None, ["missing_timestamp"]

    try:
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    except ValueError:
        return None, ["invalid_timestamp_format"]

    if dt.tzinfo is None:
        # Require explicit timezone info (e.g. Z or +00:00) to avoid ambiguous local times.
        reasons.append("missing_timezone")
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    # Reject clearly impossible future timestamps (allow small 5-min clock skew).
    if dt > now_utc + timedelta(minutes=5):
        reasons.append("timestamp_in_future")

    # Flag very old reports (e.g. > 30 days) for integrity review rather than silent acceptance.
    if dt < now_utc - timedelta(days=30):
        reasons.append("stale_timestamp")

    return dt, reasons


def validate_report(
    payload: dict,
    now_utc: datetime | None = None,
) -> ValidationResult:
    """Validate a report and classify it as accepted, quarantine, or rejected.

    - rejected: missing identity/source or severely malformed/contradictory input;
      excluded from shared pattern matching, still logged for auditors.
    - quarantine: structurally plausible but suspicious/incomplete (e.g. low confidence,
      possible_bird, stale timestamp, missing optional profile); kept out of main
      coordination score until reviewed.
    - accepted: passes integrity checks and contributes to pattern analysis.
    """
    now = now_utc or datetime.now(timezone.utc)
    reasons: list[str] = []
    hard_reject = False

    facility_id = payload.get("facility_id")
    grid_cell = payload.get("grid_cell")
    obs_type = payload.get("observation_type")
    confidence = payload.get("confidence")
    source = payload.get("source")
    altitude_band = payload.get("altitude_band", "unknown")
    raw_timestamp = payload.get("timestamp")
    notes = payload.get("notes")

    # 1. Required identity & source checks
    if not isinstance(facility_id, str) or not facility_id.strip():
        reasons.append("missing_facility_id")
        hard_reject = True

    if not isinstance(source, str) or source not in ALLOWED_SOURCES:
        reasons.append("invalid_source")
        hard_reject = True

    # 2. Allowed enums & types
    if not isinstance(obs_type, str) or obs_type not in ALLOWED_OBSERVATION_TYPES:
        reasons.append("invalid_observation_type")
        hard_reject = True

    if not isinstance(confidence, str) or confidence not in ALLOWED_CONFIDENCE_LEVELS:
        reasons.append("invalid_confidence_level")
        hard_reject = True

    if not isinstance(altitude_band, str) or altitude_band not in ALLOWED_ALTITUDE_BANDS:
        reasons.append("invalid_altitude_band")
        reasons.append("quarantine_altitude_band")

    # 3. Spatial grid check
    if not isinstance(grid_cell, str) or not grid_cell.strip():
        reasons.append("missing_grid_cell")
        hard_reject = True

    # 4. Timestamp check
    parsed_ts, ts_reasons = parse_and_check_timestamp(raw_timestamp, now)
    reasons.extend(ts_reasons)
    if "missing_timestamp" in ts_reasons or "invalid_timestamp_format" in ts_reasons or "timestamp_in_future" in ts_reasons:
        hard_reject = True

    # 5. Logical consistency checks (anti-spoofing / contradiction heuristics)
    if obs_type == "possible_bird" and confidence == "high" and source == "sensor":
        reasons.append("contradictory_bird_high_sensor_confidence")

    if isinstance(notes, str) and len(notes.strip()) == 0:
        reasons.append("empty_notes_field")

    # Compute trust score (0.0 to 1.0)
    base_score = CONFIDENCE_WEIGHTS.get(confidence, 0.2) if isinstance(confidence, str) else 0.2
    penalty = 0.0
    for r in reasons:
        if r in {"missing_facility_id", "invalid_source", "invalid_observation_type", "timestamp_in_future"}:
            penalty += 0.5
        elif r in {"invalid_timestamp_format", "missing_timestamp", "missing_grid_cell"}:
            penalty += 0.4
        else:
            penalty += 0.15

    trust_score = round(max(0.0, min(1.0, base_score - penalty)), 2)

    if hard_reject:
        status: DecisionStatus = "rejected"
    elif reasons:
        status = "quarantine"
    else:
        status = "accepted"

    return ValidationResult(
        status=status,
        flagged=status != "accepted",
        reasons=reasons,
        trust_score=trust_score,
        parsed_timestamp=parsed_ts,
    )