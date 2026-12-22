# Design: cross-site pattern detection

Workstream 3 (hub and pattern engine) · 2026-12-21 · Status: approved

## Why

MCF judges the demo on four criteria, and one of them is **how patterns are
identified**. The demo has to show, on screen, why the system decided that something
is a pattern. The core pattern in our story is one drone visiting several members'
sites over a few days, which none of them would notice alone.

## Goals

- Detect the same drone (same `signature_hash`) seen by several members in several
  cells within a time window, using only `SharedObservation` data.
- Return each pattern with its evidence and a one-sentence explanation of the rule
  that fired, so the "how" is visible without reading code.
- Make the thresholds settings, so the demo can show what changing them does.

## Non-goals

- Recurring-time-of-day patterns, hot spots and campaign build-up (later).
- Trust weighting and quarantine. Workstream 4 handles that before observations reach
  this function.
- HTTP endpoints. `GET /patterns` wraps this function later, in whichever hub wins.

## Anti-goals

- One member can create a pattern alone.
- The explanation leaks more than the shared data already holds.

## Approaches

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | Pure function over `list[SharedObservation]` in `src/ddh/patterns.py`, independent of any hub | Easy to test, and it plugs into our hub stub or TiiaKa's PoC. No live updates. | **Chosen** |
| B | Build detection inside TiiaKa's PoC (`feature/security-poc`) | Uses running code, but its reports have no drone identity, so it can't match one drone across sites without changing its format. | Rejected for now |
| C | Detection inside the hub as SQL over stored observations | Scales better, but the hub doesn't exist yet and it's harder to test. | Later, if needed |

## The rule

Defaults: `window = 72 h`, `min_members = 2`, `min_cells = 2`.

1. Skip observations whose `signature_hash` is `None`, and count how many were skipped.
2. Group the rest by `signature_hash`, and sort each group by `time_bucket`.
3. For each drone, scan its sightings in time order:
   - Start a window at the earliest unused sighting.
   - Take every sighting whose `time_bucket` is within `window` of the start.
   - If those sightings cover at least `min_members` distinct members **and**
     at least `min_cells` distinct cells, they form a pattern. The next window then
     starts at the first sighting after this one.
   - Otherwise, move the start forward by one sighting.

   Windows never overlap, so one trip yields one pattern, not many near-copies.

## Output

`detect_patterns(observations, window=..., min_members=..., min_cells=...)` returns
a `PatternReport` with:

- `patterns`: a list of `Pattern`, each holding
  - `signature_hash`
  - `members` and `cells` (sorted, distinct)
  - `first_seen` and `last_seen` (time buckets)
  - `observation_ids`, in time order
  - `explanation`, for example: *"Drone a3f9c2 seen by 3 members in 3 cells over
    41 h (rule: ≥2 members, ≥2 cells within 72 h)."*
- `skipped_unsigned`: how many observations had no signature hash

The dashboard (workstream 5) shows each pattern as a line across cells on the map,
with an evidence card. The API returns the same data as JSON.

## Left to the builder

- Whether `Pattern` and `PatternReport` are pydantic models (preferred, to match the
  contract) or dataclasses.
- How the explanation shortens the hash (first 6 characters is fine).
