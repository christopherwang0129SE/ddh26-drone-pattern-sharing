"""DDH26 Challenge 1.2 demo: four facilities report one drone, the analyst sees the pattern.

Start the hub first (integration branch):  uv run uvicorn main:app
Then in a second terminal:                 uv run python demo_run.py
Uses only the Python standard library.
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8000"
SIGNATURE = "RF-ID-7731-QUAD"
CAMPAIGN = [
    ("power_substation_01", "G5_12", "2026-12-14T18:20:00Z", "Monday evening"),
    ("water_treatment_01", "G6_12", "2026-12-14T21:40:00Z", "Monday night"),
    ("municipality_01", "G6_13", "2026-12-15T18:10:00Z", "Tuesday evening"),
    ("telecom_mast_01", "G7_13", "2026-12-16T18:30:00Z", "Wednesday evening"),
]


def call(method, path, body=None, token=None, params=None):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, method=method, data=data)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())
    except urllib.error.URLError:
        sys.exit(f"Cannot reach the hub at {BASE}. Start it first: uv run uvicorn main:app")


def token_for(subject, role, facility_id=None):
    params = {"subject": subject, "role": role}
    if facility_id:
        params["facility_id"] = facility_id
    _, body = call("POST", "/api/v1/demo/tokens", params=params)
    return body.get("access_token") or body.get("token")


def pause():
    time.sleep(1.2)  # gives the screen recording time to show each step


print("\n=== Step 1: four facilities each report one drone sighting ===\n")
for site, cell, ts, when in CAMPAIGN:
    token = token_for(f"op_{site}", "facility_operator", site)
    status, body = call(
        "POST",
        "/api/v1/reports",
        {
            "facility_id": site,
            "grid_cell": cell,
            "timestamp": ts,
            "observation_type": "drone",
            "confidence": "high",
            "source": "sensor",
            "altitude_band": "low",
            "notes": "Raw secret note",
            "drone_signature": SIGNATURE,
        },
        token,
    )
    print(f"{site:<22} {cell}  {when:<18} -> {status} {body['status']}, shared as {body['pseudonym_id']}")
    pause()

print("\n=== Step 2: a facility tries to open the regional view ===\n")
token = token_for("op_power_substation_01", "facility_operator", "power_substation_01")
status, body = call("GET", "/api/v1/reports/regional", token=token)
print(f"facility_operator -> {status} {body.get('detail')}")
pause()

print("\n=== Step 3: the regional analyst opens the regional view ===\n")
token = token_for("analyst_01", "regional_analyst")
status, body = call("GET", "/api/v1/reports/regional", token=token)
print(f"regional_analyst -> {status}")
print(f"accepted reports: {body['accepted_count']}, facilities: {body['distinct_facilities_seen']}, "
      f"confidence: {body['regional_confidence']}, missing data: {body['missing_data_warning']}")
pause()
for p in body["cross_site_patterns"]["patterns"]:
    print("\nPATTERN FOUND:")
    print("  " + p["explanation"])
    print("  members (pseudonyms): " + ", ".join(p["members"]))
    print("  cells: " + ", ".join(p["cells"]))
text = json.dumps(body)
print("\nRaw signature, facility names or notes visible to the analyst: "
      + ("YES" if SIGNATURE in text or "power_substation_01" in text or "Raw secret" in text else "none"))
pause()

print("\n=== Step 4: the auditor checks who looked ===\n")
token = token_for("auditor_01", "auditor_admin")
status, body = call("GET", "/api/v1/audit/access-log", token=token)
for q in body.get("queries", []):
    print(f"logged: {q['actor']} ({q['role']}) opened {q['endpoint']}")
print()
