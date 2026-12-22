"""End-to-end: the hub feeds its accepted reports into the cross-site pattern engine."""

from __future__ import annotations

from fastapi.testclient import TestClient

from auth_rbac import create_demo_token
from main import (
    _SEEN_REPORT_KEYS,
    AUDIT_LOG,
    DETAIL_REQUESTS,
    INTEGRITY_LOG,
    SHARED_OBSERVATIONS,
    app,
)

client = TestClient(app)

# The demo scenario: one drone passes four members' sites in four cells over two days.
CAMPAIGN = [
    ("power_substation_01", "G5_12", "2026-12-14T18:20:00Z"),
    ("water_treatment_01", "G6_12", "2026-12-14T21:40:00Z"),
    ("municipality_01", "G6_13", "2026-12-15T18:10:00Z"),
    ("telecom_mast_01", "G7_13", "2026-12-16T18:30:00Z"),
]


def setup_function() -> None:
    SHARED_OBSERVATIONS.clear()
    INTEGRITY_LOG.clear()
    AUDIT_LOG.clear()
    DETAIL_REQUESTS.clear()
    _SEEN_REPORT_KEYS.clear()


def _report(site: str, cell: str, ts: str, signature: str | None) -> None:
    token = create_demo_token(f"op_{site}", "facility_operator", facility_id=site)
    body = {
        "facility_id": site,
        "grid_cell": cell,
        "timestamp": ts,
        "observation_type": "drone",
        "confidence": "high",
        "source": "sensor",
        "altitude_band": "low",
        "notes": "Raw site note must not leak",
    }
    if signature is not None:
        body["drone_signature"] = signature
    resp = client.post("/api/v1/reports", json=body, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 201
    assert resp.json()["status"] == "accepted"


def _regional() -> dict:
    token = create_demo_token("analyst_01", "regional_analyst")
    resp = client.get("/api/v1/reports/regional", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    return resp.json()


def test_campaign_across_four_sites_is_one_explained_pattern() -> None:
    for site, cell, ts in CAMPAIGN:
        _report(site, cell, ts, signature="RF-ID-7731-QUAD")

    body = _regional()
    patterns = body["cross_site_patterns"]["patterns"]
    assert len(patterns) == 1
    p = patterns[0]
    assert p["sightings"] == 4
    assert len(p["members"]) == 4
    assert p["cells"] == ["G5_12", "G6_12", "G6_13", "G7_13"]
    assert p["explanation"].startswith("Drone ")
    assert "seen by 4 members in 4 cells over 48 h" in p["explanation"]


def test_nothing_secret_reaches_the_analyst() -> None:
    for site, cell, ts in CAMPAIGN:
        _report(site, cell, ts, signature="RF-ID-7731-QUAD")

    text = str(_regional())
    assert "RF-ID-7731-QUAD" not in text  # raw signature is hashed at ingest
    assert "power_substation_01" not in text  # members are pseudonyms
    assert "Raw site note" not in text


def test_reports_without_drone_id_are_counted_not_matched() -> None:
    for site, cell, ts in CAMPAIGN:
        _report(site, cell, ts, signature=None)

    result = _regional()["cross_site_patterns"]
    assert result["patterns"] == []
    assert result["reports_without_drone_id"] == 4


def test_one_site_alone_is_not_a_pattern() -> None:
    site, cell, ts = CAMPAIGN[0]
    _report(site, cell, ts, signature="RF-ID-7731-QUAD")
    _report(site, "G9_09", "2026-12-15T10:00:00Z", signature="RF-ID-7731-QUAD")

    assert _regional()["cross_site_patterns"]["patterns"] == []
