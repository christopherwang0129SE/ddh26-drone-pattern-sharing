"""Automated pytest suite covering RBAC, privacy coarsening, integrity flagging,
the 4 demo sites, audit logging, duplicate quarantine, and detail request flow.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from auth_rbac import create_demo_token
from main import (
    AUDIT_LOG,
    DETAIL_REQUESTS,
    INTEGRITY_LOG,
    SHARED_OBSERVATIONS,
    _SEEN_REPORT_KEYS,
    app,
)

client = TestClient(app)


def setup_function() -> None:
    """Reset in-memory stores before each test for deterministic isolation."""
    SHARED_OBSERVATIONS.clear()
    INTEGRITY_LOG.clear()
    AUDIT_LOG.clear()
    DETAIL_REQUESTS.clear()
    _SEEN_REPORT_KEYS.clear()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_missing_token_is_rejected() -> None:
    response = client.get("/api/v1/reports/regional")
    assert response.status_code == 401


def test_facility_operator_cannot_access_regional_or_audit_endpoints() -> None:
    op_token = create_demo_token(
        "op_substation",
        "facility_operator",
        facility_id="power_substation_01",
    )

    regional_resp = client.get("/api/v1/reports/regional", headers=_auth_header(op_token))
    integrity_resp = client.get("/api/v1/integrity/flags", headers=_auth_header(op_token))
    access_log_resp = client.get("/api/v1/audit/access-log", headers=_auth_header(op_token))

    assert regional_resp.status_code == 403
    assert integrity_resp.status_code == 403
    assert access_log_resp.status_code == 403


def test_valid_report_is_coarsened_and_pseudonymized() -> None:
    op_token = create_demo_token(
        "op_substation",
        "facility_operator",
        facility_id="power_substation_01",
    )
    analyst_token = create_demo_token("analyst_1", "regional_analyst")

    ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    payload = {
        "facility_id": "power_substation_01",
        "grid_cell": "G5_12",
        "timestamp": ts,
        "observation_type": "drone",
        "confidence": "high",
        "source": "sensor",
        "altitude_band": "low",
        "notes": "Sensitive raw operator note that must not leak",
    }

    post_resp = client.post("/api/v1/reports", json=payload, headers=_auth_header(op_token))
    assert post_resp.status_code == 201
    body = post_resp.json()
    assert body["status"] == "accepted"
    assert body["flagged"] is False
    assert body["pseudonym_id"].startswith("fac_")

    regional_resp = client.get("/api/v1/reports/regional", headers=_auth_header(analyst_token))
    assert regional_resp.status_code == 200
    reg_body = regional_resp.json()
    assert reg_body["accepted_count"] == 1
    assert reg_body["missing_data_warning"] is True  # Only 1 of 4 demo facilities reported.

    obs = reg_body["observations"][0]
    assert "facility_id" not in obs
    assert "notes" not in obs
    assert obs["pseudonym_id"].startswith("fac_")


def test_spoofed_facility_id_is_blocked_and_logged() -> None:
    op_token = create_demo_token(
        "op_substation",
        "facility_operator",
        facility_id="power_substation_01",
    )
    admin_token = create_demo_token("auditor_1", "auditor_admin")

    payload = {
        "facility_id": "water_treatment_01",  # Mismatches token facility_id
        "grid_cell": "G5_12",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "observation_type": "drone",
        "confidence": "high",
        "source": "manual",
    }

    resp = client.post("/api/v1/reports", json=payload, headers=_auth_header(op_token))
    assert resp.status_code == 403

    flags_resp = client.get("/api/v1/integrity/flags", headers=_auth_header(admin_token))
    assert flags_resp.status_code == 200
    assert flags_resp.json()["count"] == 1
    assert "facility_id_mismatch_with_token" in flags_resp.json()["flagged_events"][0]["reasons"]


def test_invalid_and_quarantined_reports_are_flagged_properly() -> None:
    admin_token = create_demo_token("auditor_1", "auditor_admin")

    # 1. Invalid / future timestamp -> rejected (not in shared pool, logged in integrity)
    future_ts = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    bad_resp = client.post(
        "/api/v1/reports",
        json={
            "facility_id": "municipality_01",
            "grid_cell": "G2_04",
            "timestamp": future_ts,
            "observation_type": "drone",
            "confidence": "high",
            "source": "sensor",
        },
        headers=_auth_header(admin_token),
    )
    assert bad_resp.status_code == 201
    assert bad_resp.json()["status"] == "rejected"
    assert len(SHARED_OBSERVATIONS) == 0

    # 2. Contradictory bird/sensor confidence -> quarantine (flagged, excluded from accepted pool)
    quarantine_resp = client.post(
        "/api/v1/reports",
        json={
            "facility_id": "water_treatment_01",
            "grid_cell": "G8_01",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "observation_type": "possible_bird",
            "confidence": "high",
            "source": "sensor",
        },
        headers=_auth_header(admin_token),
    )
    assert quarantine_resp.status_code == 201
    assert quarantine_resp.json()["status"] == "quarantine"

    regional_resp = client.get("/api/v1/reports/regional", headers=_auth_header(admin_token))
    assert regional_resp.json()["accepted_count"] == 0
    assert regional_resp.json()["quarantined_count"] == 1

    flags_resp = client.get("/api/v1/integrity/flags", headers=_auth_header(admin_token))
    assert flags_resp.json()["count"] == 2


def test_four_demo_sites_coarsened_and_regional_query_audited() -> None:
    sites = [
        ("power_substation_01", "sensor", "low"),
        ("water_treatment_01", "manual", "low"),
        ("municipality_01", "manual", "medium"),
        ("telecom_mast_01", "sensor", "low"),
    ]
    # An evening two days ago: relative, because reports older than 30 days are quarantined.
    evening = (datetime.now(timezone.utc) - timedelta(days=2)).replace(hour=18, minute=20)
    ts = evening.replace(second=0, microsecond=0).isoformat()

    for site_id, source, alt in sites:
        token = create_demo_token(f"op_{site_id}", "facility_operator", facility_id=site_id)
        resp = client.post(
            "/api/v1/reports",
            json={
                "facility_id": site_id,
                "grid_cell": "G5_12",
                "timestamp": ts,
                "observation_type": "drone",
                "confidence": "high",
                "source": source,
                "altitude_band": alt,
                "notes": "Raw site note must not leak",
            },
            headers=_auth_header(token),
        )
        assert resp.status_code == 201
        assert resp.json()["status"] == "accepted"

    analyst_token = create_demo_token("analyst_1", "regional_analyst")
    reg_resp = client.get("/api/v1/reports/regional", headers=_auth_header(analyst_token))
    assert reg_resp.status_code == 200
    reg_body = reg_resp.json()
    assert reg_body["accepted_count"] == 4
    assert reg_body["missing_data_warning"] is False

    admin_token = create_demo_token("auditor_1", "auditor_admin")
    log_resp = client.get("/api/v1/audit/access-log", headers=_auth_header(admin_token))
    assert log_resp.status_code == 200
    assert log_resp.json()["count"] == 1
    assert log_resp.json()["queries"][0]["actor"] == "analyst_1"


def test_duplicate_report_is_quarantined_and_logged() -> None:
    token = create_demo_token(
        "op_substation",
        "facility_operator",
        facility_id="power_substation_01",
    )
    payload = {
        "facility_id": "power_substation_01",
        "grid_cell": "G5_12",
        "timestamp": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        "observation_type": "drone",
        "confidence": "high",
        "source": "sensor",
        "altitude_band": "low",
    }

    first = client.post("/api/v1/reports", json=payload, headers=_auth_header(token))
    second = client.post("/api/v1/reports", json=payload, headers=_auth_header(token))

    assert first.status_code == 201
    assert first.json()["status"] == "accepted"
    assert second.status_code == 201
    assert second.json()["status"] == "quarantine"
    assert "duplicate_report_detected" in second.json()["reasons"]


def test_detail_request_and_facility_approval_flow() -> None:
    op_token = create_demo_token(
        "op_mast",
        "facility_operator",
        facility_id="telecom_mast_01",
    )
    analyst_token = create_demo_token("analyst_1", "regional_analyst")

    ts = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    post_resp = client.post(
        "/api/v1/reports",
        json={
            "facility_id": "telecom_mast_01",
            "grid_cell": "G5_12",
            "timestamp": ts,
            "observation_type": "drone",
            "confidence": "high",
            "source": "sensor",
            "altitude_band": "low",
        },
        headers=_auth_header(op_token),
    )
    pseudo_id = post_resp.json()["pseudonym_id"]

    req_resp = client.post(
        "/api/v1/detail-requests",
        json={
            "target_pseudonym_id": pseudo_id,
            "bucket_label": post_resp.json()["bucket_label"],
            "reason": "Correlated Tuesday hover pattern",
        },
        headers=_auth_header(analyst_token),
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["request_id"]

    dec_resp = client.post(
        f"/api/v1/detail-requests/{req_id}/decision",
        json={"decision": "approved", "shared_summary": "Short hover near north gate"},
        headers=_auth_header(op_token),
    )
    assert dec_resp.status_code == 200
    assert dec_resp.json()["status"] == "approved"
    assert dec_resp.json()["shared_summary"] == "Short hover near north gate"