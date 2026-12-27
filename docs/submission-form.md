2026-12-22 # Final submission form: our answers

DDH26 Nordic · Challenge 1.2 · MCF. Submitted on <date>.

## Your solution

Challenge 1.2 asks civilian actors to spot coordinated drone mapping without classified
intelligence. Our solution is a secure hub where facilities such as power substations, water
plants and municipalities share drone sightings. On arrival, each report is minimised: a
pseudonym for the facility, a coarse grid cell, a one-hour window and a keyed hash of the
drone's signature. A pattern engine flags the same drone seen by at least two members in at
least two grid cells within 72 hours, and explains why in one sentence. Role-based access,
spoof and duplicate checks and an audit log protect the shared picture.

## Project status

Technology: we estimate TRL 4. A working prototype connects the sharing hub to the pattern
engine and passes 43 tests, 8 of them for security. In a four-site scenario it linked four
sightings into one explained pattern without sharing any facility name or note. All data is
simulated, with no real sensors yet. Still to come: a leak test, hashing inside each facility,
and signed sensor reports. Commercialisation: early, with no users or revenue yet. We propose
a regional pilot with MCF, county civil defence and a few energy, water and municipal sites,
hosted in a trusted Swedish or EU cloud.

## Categories ticked

| Group | Ticked |
|---|---|
| Main categories | Plan & Protect, Detect and track |
| Solution categories | C2 / SA systems, Sensor fusion, Methods & Tactics |
| System categories | Digi. platforms / Software / Sims, Information security |
| Arenas | Air, Land |
