"""Bridge between the hub (main.py) and the cross-site pattern engine (ddh.patterns).

The hub stores coarsened records. This module turns the accepted ones into the
shared contract (ddh.contract.SharedObservation) and runs detect_patterns on them.
Only pseudonyms, grid cells, hour buckets and hashed drone signatures cross over.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ddh.contract import Confidence, DroneClass, SharedObservation
from ddh.patterns import detect_patterns


def hash_drone_signature(signature: str | None, hmac_secret: str) -> str | None:
    """Keyed hash of a sensor's drone signature, so the raw value never leaves ingest."""
    if not signature or not signature.strip():
        return None
    normalized = signature.strip().lower().encode("utf-8")
    digest = hmac.new(hmac_secret.encode("utf-8"), b"drone:" + normalized, hashlib.sha256)
    return digest.hexdigest()[:16]


def hour_bucket(timestamp_utc: datetime) -> datetime:
    """The start of the hour, in UTC: the same 60-minute coarsening the hub uses."""
    utc = timestamp_utc.astimezone(UTC)
    return utc.replace(minute=0, second=0, microsecond=0)


def _drone_class(observation_type: str | None) -> DroneClass:
    value = (observation_type or "").strip().lower()
    return DroneClass(value) if value in {c.value for c in DroneClass} else DroneClass.UNKNOWN


def _confidence(value: str | None) -> Confidence:
    v = (value or "").strip().lower()
    return Confidence(v) if v in {c.value for c in Confidence} else Confidence.LOW


def to_shared_observation(record: dict[str, Any]) -> SharedObservation:
    """One accepted hub record, in the shared contract's shape."""
    return SharedObservation(
        observation_id=UUID(record["observation_id"]),
        member=record["pseudonym_id"],
        cell=record["grid_cell"],
        time_bucket=record["time_bucket"],
        drone_class=_drone_class(record.get("observation_type")),
        signature_hash=record.get("signature_hash"),
        heading=None,
        confidence=_confidence(record.get("confidence")),
        sig="hub-ingest",  # the hub has already authenticated the sender by token
    )


def cross_site_patterns(accepted_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Run the pattern engine on accepted hub records."""
    usable = [r for r in accepted_records if r.get("time_bucket") is not None]
    report = detect_patterns(to_shared_observation(r) for r in usable)
    return {
        "patterns": [
            {
                "explanation": p.explanation,
                "members": p.members,
                "cells": p.cells,
                "first_seen": p.first_seen.isoformat(),
                "last_seen": p.last_seen.isoformat(),
                "sightings": len(p.observation_ids),
            }
            for p in report.patterns
        ],
        "reports_without_drone_id": report.skipped_unsigned,
    }
