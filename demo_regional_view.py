"""Demo for the screen recording: one drone surveys four members' sites, and the analyst sees it.

Run it one of two ways:

    uv run python demo_regional_view.py
        Runs the hub inside this script. Nothing else to start.

    uv run uvicorn main:app            (in one terminal)
    uv run python demo_regional_view.py --url http://127.0.0.1:8000
        Talks to a running hub, so its log is visible too. Restart the hub before each
        take: it remembers reports, and a repeated report is quarantined as a duplicate.

Add --pause 1.5 to slow the output down for the camera.
"""

from __future__ import annotations

import argparse
import time
from datetime import UTC, datetime, timedelta

import httpx

RAW_SIGNATURE = "RF-ID-7731-QUAD"
OTHER_DRONE = "RF-ID-0420-WING"
SITE_NOTE = "Raw site note: fence repair at gate 3"

SITES = {
    "power_substation_01": "Power substation",
    "water_treatment_01": "Water treatment plant",
    "municipality_01": "Municipality",
    "telecom_mast_01": "Telecom mast",
}


def campaign(now: datetime) -> list[tuple[str, str, datetime, str]]:
    """Four sightings of one drone over two days, ending yesterday evening.

    Dates are relative to today, so the hub never rejects them as stale.
    """
    day0 = (now - timedelta(days=3)).replace(hour=18, minute=20, second=0, microsecond=0)
    return [
        ("power_substation_01", "G5_12", day0, RAW_SIGNATURE),
        ("water_treatment_01", "G6_12", day0 + timedelta(hours=3, minutes=20), RAW_SIGNATURE),
        ("municipality_01", "G6_13", day0 + timedelta(days=1, minutes=-10), RAW_SIGNATURE),
        ("telecom_mast_01", "G7_13", day0 + timedelta(days=2, minutes=10), RAW_SIGNATURE),
        # A different drone, seen once at one site: background noise, not a pattern.
        ("municipality_01", "G6_13", day0 + timedelta(days=1, hours=2), OTHER_DRONE),
    ]


def token(client: httpx.Client, subject: str, role: str, facility_id: str | None = None) -> dict:
    params = {"subject": subject, "role": role}
    if facility_id:
        params["facility_id"] = facility_id
    resp = client.post("/api/v1/demo/tokens", params=params)
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def run(client: httpx.Client, pause: float) -> None:
    def say(text: str = "") -> None:
        print(text)
        if text:
            time.sleep(pause)

    say("1. Each member reports what its own sensors saw")
    say("   (only to the hub, and never seeing each other's reports)")
    say()
    for site, cell, when, signature in campaign(datetime.now(UTC)):
        body = {
            "facility_id": site,
            "grid_cell": cell,
            "timestamp": when.isoformat().replace("+00:00", "Z"),
            "observation_type": "drone",
            "confidence": "high",
            "source": "sensor",
            "altitude_band": "low",
            "notes": SITE_NOTE,
            "drone_signature": signature,
        }
        headers = token(client, f"op_{site}", "facility_operator", site)
        resp = client.post("/api/v1/reports", json=body, headers=headers)
        resp.raise_for_status()
        result = resp.json()
        say(
            f"   {SITES[site]:<22} cell {cell}  {when:%a %H:%M}  "
            f"drone {signature}  ->  {result['status']}"
        )

    say()
    say("2. A facility operator tries to open the regional picture")
    resp = client.get(
        "/api/v1/reports/regional",
        headers=token(client, "op_power_substation_01", "facility_operator", "power_substation_01"),
    )
    say(f"   -> {resp.status_code} {resp.json()['detail']}")

    say()
    say("3. The regional analyst opens the regional picture")
    resp = client.get(
        "/api/v1/reports/regional", headers=token(client, "analyst_01", "regional_analyst")
    )
    resp.raise_for_status()
    view = resp.json()
    found = view["cross_site_patterns"]
    members_seen = view["distinct_facilities_seen"]
    say(f"   {view['accepted_count']} accepted reports from {members_seen} members")
    say(f"   Cross-site patterns found: {len(found['patterns'])}")
    for p in found["patterns"]:
        say()
        say(f"   >> {p['explanation']}")
        say(f"      members (pseudonyms): {', '.join(p['members'])}")
        say(f"      cells:                {', '.join(p['cells'])}")
        say(f"      first seen:           {p['first_seen']}")
        say(f"      last seen:            {p['last_seen']}")

    say()
    say("4. What the analyst did NOT receive")
    text = str(view)
    checks = [
        (RAW_SIGNATURE, "the drone's raw radio signature"),
        ("power_substation_01", "any facility name"),
        ("Raw site note", "the sites' own notes"),
    ]
    for secret, label in checks:
        mark = "OK  " if secret not in text else "LEAK"
        say(f"   [{mark}] {label}")

    say()
    say("5. A member tries to report in another member's name")
    spoof = {
        "facility_id": "power_substation_01",  # pretends to be the substation
        "grid_cell": "G5_12",
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "observation_type": "drone",
        "confidence": "high",
        "source": "sensor",
    }
    headers = token(client, "op_water_treatment_01", "facility_operator", "water_treatment_01")
    resp = client.post("/api/v1/reports", json=spoof, headers=headers)
    say(f"   -> {resp.status_code} {resp.json()['detail']}")

    say()
    say("6. The auditor checks the integrity log")
    headers = token(client, "auditor_01", "auditor_admin")
    resp = client.get("/api/v1/integrity/flags", headers=headers)
    for event in resp.json()["flagged_events"]:
        say(f"   [{event['status']}] {', '.join(event['reasons'])}  (sent by {event['actor']})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", help="a running hub, e.g. http://127.0.0.1:8000")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between lines")
    args = parser.parse_args()

    if args.url:
        with httpx.Client(base_url=args.url, timeout=10) as client:
            run(client, args.pause)
    else:
        import warnings

        warnings.filterwarnings("ignore", message=".*starlette.testclient.*")
        from fastapi.testclient import TestClient

        from main import app

        with TestClient(app) as client:
            run(client, args.pause)


if __name__ == "__main__":
    main()
