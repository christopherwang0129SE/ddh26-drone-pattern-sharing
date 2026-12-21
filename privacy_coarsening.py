"""Module 1: Privacy-preserving coarsening and HMAC pseudonymization.

Converts raw-ish observation inputs into shareable, non-identifying fields
without exposing organization names, exact coordinates, or raw sensor logs.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timezone


def pseudonymize_facility_id(facility_id: str, hmac_secret: str) -> str:
    """Derive a deterministic pseudonym for a facility using HMAC-SHA256.

    The secret key stays on the server/hub so external viewers cannot reverse
    the mapping from a shared identifier back to a real organization name.
    """
    normalized = facility_id.strip().lower().encode("utf-8")
    secret = hmac_secret.encode("utf-8")
    digest = hmac.new(secret, normalized, hashlib.sha256).hexdigest()
    # Short prefix improves readability in demos; production may use longer digests.
    return f"fac_{digest[:12]}"


def coarsen_grid_cell(grid_cell: str, crisis_mode: bool = False) -> str:
    """Normalize and optionally further coarsen a spatial grid cell.

    Default demo resolution assumes e.g. 5x5 km cells; crisis_mode can step up
    to a broader sector bucket to reduce exposure under heightened threat levels.
    """
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", grid_cell.strip().upper())
    if not cleaned:
        return "GRID_UNKNOWN"
    if crisis_mode:
        # Collapse fine cell IDs (e.g. G5_12) into a coarser regional sector prefix.
        prefix = cleaned.split("_")[0][:4]
        return f"SEC_{prefix}"
    return cleaned


def coarsen_time_bucket(
    timestamp_utc: datetime,
    bucket_minutes: int = 60,
    crisis_mode: bool = False,
) -> dict[str, str]:
    """Coarsen a UTC timestamp into weekday + time window (e.g. 30-60 min).

    Keeping weekday and a bounded window preserves recurring patterns (such as
    Tuesday evening overflights) while avoiding exact minute-level tracking.
    """
    utc_dt = timestamp_utc.astimezone(timezone.utc)
    effective_minutes = 120 if crisis_mode else bucket_minutes
    if effective_minutes not in (30, 60, 120):
        raise ValueError("bucket_minutes must be 30, 60, or 120")

    total_minutes = utc_dt.hour * 60 + utc_dt.minute
    start_minutes = (total_minutes // effective_minutes) * effective_minutes
    end_minutes = min(start_minutes + effective_minutes - 1, 23 * 60 + 59)

    start_h, start_m = divmod(start_minutes, 60)
    end_h, end_m = divmod(end_minutes, 60)

    weekday = utc_dt.strftime("%A").lower()
    window = f"{start_h:02d}:{start_m:02d}-{end_h:02d}:{end_m:02d}"
    return {
        "weekday": weekday,
        "time_window": window,
        "bucket_label": f"{weekday}_{window}",
    }


def build_pattern_fingerprint(
    grid_cell: str,
    bucket_label: str,
    observation_type: str,
    altitude_band: str,
    hmac_secret: str,
) -> str:
    """Create a salted/keyed pattern fingerprint for cross-site matching.

    Allows matching recurring profiles across facilities without sharing raw logs.
    """
    payload = f"{grid_cell}|{bucket_label}|{observation_type}|{altitude_band}".encode("utf-8")
    digest = hmac.new(hmac_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"pat_{digest[:12]}"