"""FastAPI prototype for secure, privacy-preserving drone observation sharing.

Includes:
- POST /api/v1/reports (validation + duplicate check + coarsening + flagging)
- GET  /api/v1/reports/facility (scoped to caller's facility)
- GET  /api/v1/reports/regional (RBAC-protected + AUDIT_LOG / ACCESS_LOG)
- GET  /api/v1/integrity/flags (auditor/admin integrity & quarantine log)
- GET  /api/v1/audit/access-log (auditor/admin regional query audit log)
- POST /api/v1/detail-requests & decision endpoint (scoped detail request workflow)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field

from auth_rbac import (
    RoleName,
    create_demo_token,
    decode_and_verify_token,
    get_hmac_secret,
)
from privacy_coarsening import (
    build_pattern_fingerprint,
    coarsen_grid_cell,
    coarsen_time_bucket,
    pseudonymize_facility_id,
)
from validation_trust import validate_report
from pattern_bridge import cross_site_patterns, hash_drone_signature, hour_bucket

app = FastAPI(
    title="Secure Civilian Drone Sharing PoC",
    version="0.2.0",
)

DEMO_FACILITIES = (
    "power_substation_01",
    "water_treatment_01",
    "municipality_01",
    "telecom_mast_01",
)


class ReportIn(BaseModel):
    """Incoming observation payload (accepts extra fields for integrity tests)."""

    model_config = ConfigDict(extra="allow")

    facility_id: str | None = Field(default=None)
    grid_cell: str | None = Field(default=None)
    timestamp: str | None = Field(default=None)
    observation_type: str | None = Field(default=None)
    confidence: str | None = Field(default=None)
    source: str | None = Field(default=None)
    altitude_band: str = Field(default="unknown")
    notes: str | None = Field(default=None)
    drone_signature: str | None = Field(default=None)  # raw sensor signature; only its keyed hash is stored


class DetailRequestIn(BaseModel):
    """Analyst request for more context from a specific pseudonymized facility."""

    target_pseudonym_id: str
    bucket_label: str
    reason: str


class DetailDecisionIn(BaseModel):
    """Facility operator decision on an incoming detail request."""

    decision: Literal["approved", "denied"]
    shared_summary: str | None = None


# In-memory stores for hackathon PoC (swap with SQLite/Postgres in production).
SHARED_OBSERVATIONS: list[dict[str, Any]] = []
INTEGRITY_LOG: list[dict[str, Any]] = []
AUDIT_LOG: list[dict[str, Any]] = []  # Tracks regional queries (also aliased as ACCESS_LOG).
ACCESS_LOG = AUDIT_LOG
DETAIL_REQUESTS: dict[str, dict[str, Any]] = {}
_SEEN_REPORT_KEYS: set[tuple[str, str, str, str, str]] = set()


def require_roles(*allowed_roles: RoleName):
    """Enforce server-side role checks on every protected endpoint."""

    def _checker(claims: dict = Depends(decode_and_verify_token)) -> dict:
        if claims.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this resource",
            )
        return claims

    return _checker


@app.post("/api/v1/reports", status_code=status.HTTP_201_CREATED)
def ingest_report(
    report: ReportIn,
    claims: dict = Depends(require_roles("facility_operator", "regional_analyst", "auditor_admin")),
    crisis_mode: bool = Query(default=False),
) -> dict[str, Any]:
    """Validate, deduplicate, coarsen, flag, and store an incoming drone observation."""
    raw_dict = report.model_dump()

    caller_role = claims.get("role")
    caller_facility = claims.get("facility_id")
    if caller_role == "facility_operator" and caller_facility and raw_dict.get("facility_id") != caller_facility:
        INTEGRITY_LOG.append(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "actor": claims.get("sub"),
                "status": "rejected",
                "flagged": True,
                "reasons": ["facility_id_mismatch_with_token"],
                "submitted_facility_id": raw_dict.get("facility_id"),
            }
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token facility_id does not match report facility_id",
        )

    validation = validate_report(raw_dict)
    hmac_secret = get_hmac_secret()

    facility_raw = (raw_dict.get("facility_id") or "unknown").strip()
    pseudonym_id = pseudonymize_facility_id(facility_raw, hmac_secret)
    grid_cell = coarsen_grid_cell(raw_dict.get("grid_cell") or "", crisis_mode=crisis_mode)

    if validation.parsed_timestamp is not None:
        time_info = coarsen_time_bucket(validation.parsed_timestamp, bucket_minutes=60, crisis_mode=crisis_mode)
    else:
        time_info = {"weekday": "unknown", "time_window": "unknown", "bucket_label": "unknown"}

    obs_type = raw_dict.get("observation_type") or "unknown"
    altitude_band = raw_dict.get("altitude_band") or "unknown"
    fingerprint = build_pattern_fingerprint(
        grid_cell=grid_cell,
        bucket_label=time_info["bucket_label"],
        observation_type=obs_type,
        altitude_band=altitude_band,
        hmac_secret=hmac_secret,
    )

    # Lightweight duplicate check: same facility + coarsened bucket + grid + type + altitude.
    dedup_key = (pseudonym_id, grid_cell, time_info["bucket_label"], obs_type, altitude_band)
    is_duplicate = validation.parsed_timestamp is not None and dedup_key in _SEEN_REPORT_KEYS

    final_status = validation.status
    reasons = list(validation.reasons)
    trust_score = validation.trust_score

    if is_duplicate and final_status != "rejected":
        final_status = "quarantine"
        reasons.append("duplicate_report_detected")
        trust_score = round(max(0.0, trust_score - 0.25), 2)
    elif validation.parsed_timestamp is not None and final_status == "accepted":
        _SEEN_REPORT_KEYS.add(dedup_key)

    flagged = final_status != "accepted"

    if flagged:
        INTEGRITY_LOG.append(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "actor": claims.get("sub"),
                "pseudonym_id": pseudonym_id,
                "status": final_status,
                "flagged": True,
                "reasons": reasons,
                "trust_score": trust_score,
            }
        )

    if final_status == "rejected":
        return {
            "status": "rejected",
            "flagged": True,
            "reasons": reasons,
            "trust_score": trust_score,
        }

    record = {
        "observation_id": str(uuid4()),
        "signature_hash": hash_drone_signature(raw_dict.get("drone_signature"), hmac_secret),
        "time_bucket": hour_bucket(validation.parsed_timestamp) if validation.parsed_timestamp else None,
        "facility_id": facility_raw,  # Internal only; stripped before regional/cross-org sharing.
        "pseudonym_id": pseudonym_id,
        "grid_cell": grid_cell,
        "weekday": time_info["weekday"],
        "time_window": time_info["time_window"],
        "bucket_label": time_info["bucket_label"],
        "observation_type": obs_type,
        "confidence": raw_dict.get("confidence"),
        "altitude_band": altitude_band,
        "source": raw_dict.get("source"),
        "pattern_fingerprint": fingerprint,
        "status": final_status,
        "flagged": flagged,
        "trust_score": trust_score,
    }
    SHARED_OBSERVATIONS.append(record)

    return {
        "status": final_status,
        "flagged": flagged,
        "reasons": reasons,
        "trust_score": trust_score,
        "pseudonym_id": pseudonym_id,
        "bucket_label": time_info["bucket_label"],
    }


@app.get("/api/v1/reports/facility")
def get_facility_reports(
    claims: dict = Depends(require_roles("facility_operator", "regional_analyst", "auditor_admin")),
) -> dict[str, Any]:
    """Return observations scoped to the caller's facility (or all for elevated roles)."""
    role = claims.get("role")
    caller_facility = claims.get("facility_id")

    if role == "facility_operator":
        items = [r for r in SHARED_OBSERVATIONS if r["facility_id"] == caller_facility]
    else:
        items = list(SHARED_OBSERVATIONS)

    hidden = {"facility_id", "time_bucket"}
    sanitized = [{k: v for k, v in item.items() if k not in hidden} for item in items]
    return {"count": len(sanitized), "reports": sanitized}


@app.get("/api/v1/reports/regional")
def get_regional_picture(
    claims: dict = Depends(require_roles("regional_analyst", "auditor_admin")),
) -> dict[str, Any]:
    """Return coarsened regional pattern summary, missing-data warning, and audit every query."""
    accepted = [r for r in SHARED_OBSERVATIONS if r["status"] == "accepted"]
    quarantined = [r for r in SHARED_OBSERVATIONS if r["status"] == "quarantine"]

    unique_facilities = {r["pseudonym_id"] for r in accepted}
    expected_demo_facilities = len(DEMO_FACILITIES)
    coverage_ratio = min(1.0, len(unique_facilities) / expected_demo_facilities)

    avg_trust = (
        round(sum(r["trust_score"] for r in accepted) / len(accepted), 2)
        if accepted
        else 0.0
    )
    confidence_level = round(avg_trust * (0.5 + 0.5 * coverage_ratio), 2)

    pattern_counts: dict[str, int] = {}
    for r in accepted:
        fp = r["pattern_fingerprint"]
        pattern_counts[fp] = pattern_counts.get(fp, 0) + 1

    # Record every successful regional picture query for auditability.
    AUDIT_LOG.append(
        {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "actor": claims.get("sub"),
            "role": claims.get("role"),
            "endpoint": "/api/v1/reports/regional",
            "accepted_count": len(accepted),
            "missing_data_warning": len(unique_facilities) < expected_demo_facilities,
        }
    )

    coarsened_items = [
        {
            "pseudonym_id": r["pseudonym_id"],
            "grid_cell": r["grid_cell"],
            "bucket_label": r["bucket_label"],
            "observation_type": r["observation_type"],
            "altitude_band": r["altitude_band"],
            "pattern_fingerprint": r["pattern_fingerprint"],
            "trust_score": r["trust_score"],
        }
        for r in accepted
    ]

    return {
        "accepted_count": len(accepted),
        "quarantined_count": len(quarantined),
        "distinct_facilities_seen": len(unique_facilities),
        "missing_data_warning": len(unique_facilities) < expected_demo_facilities,
        "regional_confidence": confidence_level,
        "pattern_counts": pattern_counts,
        "cross_site_patterns": cross_site_patterns(accepted),
        "observations": coarsened_items,
    }


@app.get("/api/v1/integrity/flags")
def get_integrity_flags(
    claims: dict = Depends(require_roles("auditor_admin")),
) -> dict[str, Any]:
    """Return flagged/rejected/quarantined entries for integrity auditing."""
    return {
        "count": len(INTEGRITY_LOG),
        "flagged_events": INTEGRITY_LOG,
    }


@app.get("/api/v1/audit/access-log")
def get_access_log(
    claims: dict = Depends(require_roles("auditor_admin")),
) -> dict[str, Any]:
    """Return audit log of queries against the restricted regional picture."""
    return {
        "count": len(AUDIT_LOG),
        "queries": AUDIT_LOG,
    }


@app.post("/api/v1/detail-requests", status_code=status.HTTP_201_CREATED)
def create_detail_request(
    req: DetailRequestIn,
    claims: dict = Depends(require_roles("regional_analyst", "auditor_admin")),
) -> dict[str, Any]:
    """Analyst requests more context from a facility (requires explicit facility approval)."""
    req_id = f"req_{uuid4().hex[:8]}"
    entry = {
        "request_id": req_id,
        "requested_by": claims.get("sub"),
        "target_pseudonym_id": req.target_pseudonym_id,
        "bucket_label": req.bucket_label,
        "reason": req.reason,
        "status": "pending",
        "shared_summary": None,
    }
    DETAIL_REQUESTS[req_id] = entry
    return entry


@app.post("/api/v1/detail-requests/{request_id}/decision")
def decide_detail_request(
    request_id: str,
    decision_in: DetailDecisionIn,
    claims: dict = Depends(require_roles("facility_operator", "auditor_admin")),
) -> dict[str, Any]:
    """Facility approves or denies releasing scoped extra detail for an incident."""
    entry = DETAIL_REQUESTS.get(request_id)
    if not entry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Request not found")

    if claims.get("role") == "facility_operator":
        caller_pseudo = pseudonymize_facility_id(claims.get("facility_id") or "", get_hmac_secret())
        if caller_pseudo != entry["target_pseudonym_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Facility can only decide requests targeting its own pseudonym",
            )

    entry["status"] = decision_in.decision
    entry["decided_by"] = claims.get("sub")
    entry["shared_summary"] = (
        decision_in.shared_summary if decision_in.decision == "approved" else None
    )
    return entry


@app.post("/api/v1/demo/tokens")
def issue_demo_token(
    subject: str,
    role: RoleName,
    facility_id: str | None = None,
) -> dict[str, str]:
    """Helper endpoint for hackathon demos to mint a short-lived JWT."""
    token = create_demo_token(subject=subject, role=role, facility_id=facility_id)
    return {"access_token": token, "token_type": "bearer"}