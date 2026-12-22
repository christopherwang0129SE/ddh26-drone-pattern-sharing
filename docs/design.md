# Design: Sharing drone-activity patterns across civilian organizations

DDH26 Nordic · Challenge 1.2 · Host: MCF (Myndigheten för civilt försvar)
Status: agreed direction, 2026-12-14 · Submission deadline: 2026-12-20

## The challenge (verbatim)

> Develop methods, processes, or technical solutions that enable multiple civilian
> organizations to detect and understand patterns in drone activity over time and
> across locations. How can observations be shared without exposing sensitive
> information?

## The idea in one paragraph

Several civilian organizations, such as a power substation, a water utility and a
regional airport, each see drones over their own site. A single sighting tells one
organization very little. If they pooled their sightings, they could spot a drone
that is surveying several sites in turn. Today they don't pool them, because a
sighting report also reveals where their sensors are, what those sensors can and
cannot see, and what happens at the site. We build a system in which each
organization strips the sensitive detail from its sightings *before they leave the
building*. A shared hub then finds the patterns across organizations, and the hub
copes with false, broken or malicious reports.

**Demo story:** three organizations. None of them sees enough on its own. Together
they detect a reconnaissance campaign without revealing where their sensors are.

## Goals

- Show that a cross-site pattern, such as one drone visiting several sites over days,
  can be detected from sanitized data alone.
- Show *how much* sensitive information the shared data leaks, measured rather
  than claimed.
- Show that the system stays useful when some reports are wrong: false positives,
  broken sensors, duplicates, a deliberately injected false report.
- Provide a replayable demo with a map and timeline for the jury video.

## Non-goals

- Real sensors, real drones or real radio. Everything is simulated.
- Detecting drones from raw sensor signals. We assume each organization already has
  *some* detection and start from its detections.
- Production-grade cryptography or a legal framework for data sharing. We describe
  these in the pitch and do not build them.

## Anti-goals (things that would make this a failure even if it works)

- The shared data lets an outsider reconstruct where the sites or sensors are.
- One bad or hostile source can trigger, or suppress, an alert on its own.
- The demo needs an explanation of the code to make sense. The story must be
  visible on screen.

## Constraints

- Six days (14 to 20 December 2026), with a distributed team.
- Legal: simulation only, so there's no transmitting, jamming or interception.
- Digital-first event: the deliverable is the concept, the results and a demo.

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Central hub, sanitized at the edge.** Each organization strips sensitive detail locally and sends to one hub run by a neutral party (for example MCF). | Simple, one place for pattern analysis, easy to demo. Needs a trusted hub operator, but the hub never receives raw data. | **Chosen** |
| B | Peer-to-peer. Organizations share directly with each other and every member runs its own analysis. | No central party, but harder to keep consistent and much harder to demo in six days. | Rejected |
| C | Cryptographic matching, such as secure multi-party computation or private set intersection. | Strongest privacy, but too heavy to build in six days. | Mention in the pitch as the next step |

## How it works

```
 Org A node ─┐                                   ┌─> patterns / alerts
 Org B node ─┼─ sanitized, signed observations ─>│ Hub │─> trust scores
 Org C node ─┘                                   └─> heatmap / timeline ─> Dashboard
      ^
 Scenario engine (simulated drones, sensors, faults) ──> Scorecard
```

### The five workstreams

The team picks owners for these. Each one builds against the shared data contract
below, so all five can work in parallel from day one.

1. **Scenario engine and local nodes.** Simulates sites, sensors and drone flights,
   and turns them into raw detections per organization. Scenarios are files, for
   example "recon campaign over 3 sites", "broken sensor at site B" and "false
   report injected".
2. **Sanitizer.** Turns a raw detection into a shared observation (the rules are
   below) and signs it.
3. **Hub and pattern engine.** Receives observations over HTTP, stores them and finds
   patterns: the same drone signature at two or more members within a time window,
   recurring times of day, activity hot spots, a campaign building up.
4. **Trust and bad-data handling.** Keeps a trust score per member, requires
   corroboration before an alert, and flags impossible data such as speeds no drone
   can reach, bursts of reports, or reports from unregistered sources.
5. **Scorecard and dashboard.** For each scenario it reports whether the pattern
   was caught, how quickly, how many false alerts fired, and the measured
   information leak. It also provides the map and timeline replay for the demo.

### Shared data contract (proposal; change it as a team, early)

**Raw detection.** Never leaves the organization.
`detection_id, org_id, sensor_id, sensor_type, timestamp, lat, lon, alt_m,
signature (for example an RF fingerprint or remote-ID), drone_class, confidence`

**Shared observation.** The only thing sent to the hub.

| Field | Rule | What it hides |
|---|---|---|
| `observation_id` | Random UUID | Links to internal records |
| `member` | Pseudonym from the hub's member registry | Org name in transit or in logs |
| `cell` | Coarse map grid cell (H3, around 5 km²) instead of lat/lon | Exact sensor and site position |
| `time_bucket` | Start of a 15-minute window | Exact timing, which reveals operating patterns |
| `drone_class` | `multirotor` / `fixed_wing` / `unknown` | Sensor capability |
| `signature_hash` | Keyed hash (HMAC) of the drone signature, using a key shared by all members | The raw signature, while the same drone still matches across organizations |
| `heading` | One of 8 compass sectors | Fine-grained track |
| `confidence` | `low` / `medium` / `high` | Exact sensor performance |
| `sig` | Digital signature of the member | Makes forged reports detectable |

Sensor type, sensor ID, altitude and exact position are never shared.

**Leak metric.** Give an "attacker" only the shared data and ask them to
estimate where each site and sensor is. Report the error in metres. Larger is better.

### Hub API (proposal)

- `POST /observations`: a signed batch from a member
- `GET /patterns?from=&to=`: detected cross-site patterns
- `GET /alerts`: alerts that passed the corroboration rules
- `GET /heatmap?from=&to=`: activity per cell
- `GET /members/trust`: current trust scores

## Technology (calls made so far)

- Python 3.12, managed with `uv`, so one command sets up the same environment for
  everyone.
- FastAPI for the hub, pydantic for the data contract, SQLite for storage, `h3` for
  grid cells, pytest for tests, ruff for formatting and linting.
- GitHub Actions runs tests and linting on every pull request.
- Dashboard: up to whoever owns workstream 5. A map library such as Leaflet or
  MapLibre is the obvious fit.

## Left to the team

- Who owns which workstream.
- Exact pattern rules and thresholds.
- Which scenarios end up in the final demo.
- Dashboard technology.
