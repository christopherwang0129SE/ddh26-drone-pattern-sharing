# From isolated sightings to shared situational awareness

**DDH26 Nordic · Challenge 1.2 · MCF (Myndigheten för civilt försvar)**

A secure hub where civilian organisations, such as a power substation, a water plant, a
municipality and a telecom site, share drone sightings and see patterns that no single
organisation can see alone, without revealing who they are or exactly where their sites are.

> One sighting looks like a hobby flyer. The same drone at four sites in 48 hours looks like
> someone mapping critical infrastructure. This prototype finds that pattern and explains why.

## Presentation

- **Pitch deck (PDF):** [`media/pitch-deck.pdf`](media/pitch-deck.pdf): the challenge, our approach,
  how a pattern is identified, governance, security, results and the path to a pilot.
- **Video (MP4, 59 MB):** [`media/pitch-video.mp4`](media/pitch-video.mp4): the pitch, with the
  prototype running.
- This submission addresses **Challenge 1.2** only.

## Quick start

You need Python 3.12 and [uv](https://docs.astral.sh/uv/) (`brew install uv` or
`pip install uv`). uv installs the right Python and every dependency for you.

```bash
uv sync                                       # install everything
uv run pytest                                 # run all 43 tests
uv run python demo_regional_view.py           # run the demo story
```

The demo needs no setup and no running server. It prints, step by step:

1. Four facilities report the same drone over 48 hours, and a fifth report is a different drone.
2. A facility operator tries to open the regional picture, and is refused (403).
3. The regional analyst opens it and sees one pattern, explained:
   `Drone a1329d seen by 4 members in 4 cells over 48 h (rule: ≥2 members, ≥2 cells within 72 h).`
   The one-off drone is not flagged.
4. A check that no raw drone signature, facility name or site note reached the analyst.
5. A facility tries to report in another facility's name, and is refused.
6. The auditor's integrity log shows the refused, spoofed report.

Add `--pause 1.5` to slow the output down for a recording.

### Run the hub as a server

```bash
uv run uvicorn main:app                                          # terminal 1
uv run python demo_regional_view.py --url http://127.0.0.1:8000  # terminal 2
```

The interactive API documentation is then at <http://127.0.0.1:8000/docs>. The hub keeps
reports in memory, so restart it before each demo run, or repeated reports are quarantined as
duplicates.

## How a pattern is identified

The pattern engine is `detect_patterns` in [`src/ddh/patterns.py`](src/ddh/patterns.py).

1. **Group** sightings by the drone's hashed signature. Reports without one are counted, not
   matched.
2. **Order** each drone's sightings in time.
3. **Window:** from each sighting, look 72 hours ahead. The window includes its end.
4. **Check:** at least 2 different members **and** at least 2 different grid cells inside the
   window make a pattern. The next window starts after it, so the same drone a week later is a
   second pattern.
5. **Explain** each pattern in one sentence, built from the values that triggered it.

**Not a pattern:** one member alone, even in several cells; one cell only; sightings more than
72 h apart; two different drones. Reports the hub quarantines or rejects never reach the
engine. The 72 h window and both minimums are settings with these defaults.

## What each role sees

| Role | Sees | Does not see |
|---|---|---|
| Facility operator | its own reports | the regional picture, the audit logs |
| Regional analyst | the regional picture: cross-site patterns, confidence, coverage | facility names, notes, raw drone signatures |
| Auditor / admin | integrity flags and the access log | |

When a report arrives, the hub validates it, gives the facility a pseudonym, coarsens time to a
one-hour window, and replaces the drone's raw signature with a keyed hash (HMAC). A facility
can only report as itself. Duplicate, suspicious or stale reports are quarantined and logged,
not deleted. Every regional query is written to an access log.

### API

| Method and path | Who | What |
|---|---|---|
| `POST /api/v1/reports` | facility operator | submit a sighting |
| `GET /api/v1/reports/facility` | any role | a facility's own reports |
| `GET /api/v1/reports/regional` | analyst, auditor | the regional picture with `cross_site_patterns` |
| `GET /api/v1/integrity/flags` | auditor | quarantined and rejected reports |
| `GET /api/v1/audit/access-log` | auditor | who queried the regional picture |
| `POST /api/v1/detail-requests` | analyst | ask a facility for more detail |
| `POST /api/v1/detail-requests/{id}/decision` | facility operator | approve or deny |
| `POST /api/v1/demo/tokens` | anyone | **demo only:** issue a login token for a role |

## Configuration and secrets

The hub reads two secrets from environment variables:

| Variable | Used for |
|---|---|
| `JWT_SECRET_KEY` | signing the role-based login tokens |
| `HMAC_SECRET_KEY` | the pseudonyms for facilities and the hashes of drone signatures |

If they are not set, the hub uses built-in values marked *dev-only*, so the demo runs with no
setup. **For any real use, set both.** With a different `HMAC_SECRET_KEY`, the demo still finds
the same pattern, but the drone ID in the output differs from `a1329d`. No `.env` file is
committed, and `.gitignore` excludes them.

## Project layout

```
main.py                  the hub: FastAPI app, roles, ingest, regional view, audit
auth_rbac.py             signed role-based tokens (JWT)
privacy_coarsening.py    pseudonyms and coarsening of place and time
validation_trust.py      report validation, trust score, quarantine rules
pattern_bridge.py        turns accepted hub reports into shared observations for the engine
src/ddh/contract.py      the shared data contract (SharedObservation)
src/ddh/patterns.py      the cross-site pattern engine
demo_regional_view.py    the demo story above
docs/                    design and plans
```

## Tests

`uv run pytest` runs 43 tests:

| File | Tests | What they check |
|---|---|---|
| `tests/test_patterns.py` | 13 | the pattern rule, its edge cases and its explanation |
| `test_api.py` | 8 | hub security: roles, spoofing, quarantine, duplicates, audit, detail requests |
| `test_integration.py` | 4 | hub and engine together, and that nothing secret reaches the analyst |
| `tests/test_contract.py` | 17 | the shared data contract rejects raw fields and bad time windows |
| `tests/test_smoke.py` | 1 | the package imports |

All data is simulated. There are no real sensors, drones or radio.

## Limitations and next steps

- **Hashing moves to the facility.** In this prototype the hub receives the raw drone signature
  and hashes it on arrival. Next, each facility hashes before sending, so raw data never leaves
  it.
- **Leak test:** give an "attacker" only the shared data, and measure in metres how well they
  can locate the sites.
- **Signed sensor reports:** device certificates for sensors.
- **Cryptographic matching** (multi-party computation or private set intersection), so sites
  can match drones without sharing even hashes.
- Storage is in memory. A pilot would use a database in a trusted Swedish or EU cloud.

## Team

- **Christopher Wang**, Lund University: backend and pattern analysis
- **Tiia Kahlos**, Centria University of Applied Sciences: security and data integrity
- **Sohvi Haukkala**, LUT University: problem framing, governance and pitch
