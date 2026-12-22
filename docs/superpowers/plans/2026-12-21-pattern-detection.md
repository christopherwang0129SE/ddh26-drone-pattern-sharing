# Cross-site Pattern Detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **For this plan:** Christopher builds each step by hand. Claude guides and checks.

**Goal:** A function that finds the same drone seen by several members in several cells within a time window, and explains each pattern it finds in one sentence.

**Architecture:** A pure function, `detect_patterns`, in `src/ddh/patterns.py`. It takes `SharedObservation`s from `src/ddh/contract.py` and returns a `PatternReport`. It has no HTTP and no storage, so any hub can wrap it later.

**Tech Stack:** Python 3.12, pydantic, pytest, ruff (all already in `pyproject.toml`).

**Spec:** `docs/superpowers/specs/2026-12-21-pattern-detection-design.md`

## Global Constraints

- Defaults are `window = timedelta(hours=72)`, `min_members = 2` and `min_cells = 2`.
- Use only `SharedObservation` fields. Never take raw-detection fields.
- Run tests as `uv run pytest tests/test_patterns.py -v`. Plain `uv run pytest` breaks on the untracked `tests/test_hub.py` draft from the repo-setup work. Leave that file alone and don't commit it on this branch.
- Before each commit, run `uv run ruff format . && uv run ruff check .`. The first command fixes the layout. The second must report no errors.

## Review Focus

1. **Input not in time order:** observations shuffled before the call must give the same result. Covered by `test_unsorted_input_same_result` (Task 2).
2. **Another drone's sightings mixed in:** two signatures, each seen by one member, must not combine into a pattern. Covered by `test_different_drones_never_combine` (Task 2).
3. **A sighting exactly 72 h after the start:** it counts, because the window includes its end. Covered by `test_window_edge_is_inclusive` (Task 2).
4. **One member reporting the same drone in two cells:** that is still only one member, so no pattern. Covered by `test_one_member_alone_is_not_a_pattern` (Task 2).
5. **The same drone coming back weeks later:** that is two patterns, not one. Covered by `test_two_trips_give_two_patterns` (Task 2).

---

### Task 1: Result types, and skipping observations without a hash

**Files:**
- Create: `src/ddh/patterns.py`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Consumes: `SharedObservation`, `DroneClass`, `Confidence` from `ddh.contract`
- Produces:
  ```python
  DEFAULT_WINDOW: timedelta  # timedelta(hours=72)

  class Pattern(BaseModel):          # frozen
      signature_hash: str
      members: list[str]             # distinct, sorted
      cells: list[str]               # distinct, sorted
      first_seen: datetime
      last_seen: datetime
      observation_ids: list[UUID]    # in time order
      explanation: str

  class PatternReport(BaseModel):
      patterns: list[Pattern]        # sorted by first_seen
      skipped_unsigned: int

  def detect_patterns(
      observations: Iterable[SharedObservation],
      *,
      window: timedelta = DEFAULT_WINDOW,
      min_members: int = 2,
      min_cells: int = 2,
  ) -> PatternReport: ...
  ```

- [ ] **Step 1: Write the test helper and two failing tests in `tests/test_patterns.py`**

```python
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from ddh.contract import Confidence, DroneClass, SharedObservation
from ddh.patterns import detect_patterns

BASE = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)  # aligned to a 15-minute bucket


def obs(member: str, cell: str, hours: float, sig: str | None = "drone-a") -> SharedObservation:
    """A sighting `hours` after BASE. Use whole or quarter hours so the bucket stays aligned."""
    return SharedObservation(
        observation_id=uuid4(),
        member=member,
        cell=cell,
        time_bucket=BASE + timedelta(hours=hours),
        drone_class=DroneClass.MULTIROTOR,
        signature_hash=sig,
        heading=None,
        confidence=Confidence.HIGH,
        sig="test-signature",
    )


def test_no_observations_no_patterns():
    report = detect_patterns([])
    assert report.patterns == []
    assert report.skipped_unsigned == 0


def test_unsigned_observations_are_skipped_and_counted():
    report = detect_patterns([obs("m1", "c1", 0, sig=None), obs("m2", "c2", 1, sig=None)])
    assert report.patterns == []
    assert report.skipped_unsigned == 2
```

- [ ] **Step 2: Run the tests and check that they fail**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: an error during collection, `ModuleNotFoundError: No module named 'ddh.patterns'`

- [ ] **Step 3: Write `Pattern`, `PatternReport`, `DEFAULT_WINDOW` and `detect_patterns` in `src/ddh/patterns.py`, with the exact signatures above**

For now `detect_patterns` only counts observations whose `signature_hash is None` and returns no patterns. Give `Pattern` the setting `model_config = ConfigDict(frozen=True)`, as the contract does.

- [ ] **Step 4: Run the tests and check that they pass**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add tests/test_patterns.py src/ddh/patterns.py
git commit -m "Add pattern result types and skip unsigned observations"
```

---

### Task 2: The window rule

**Files:**
- Modify: `src/ddh/patterns.py`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Consumes: everything from Task 1
- Produces: `detect_patterns` returns real patterns. Its signature doesn't change.

- [ ] **Step 1: Add the failing tests**

```python
def test_recon_campaign_is_one_pattern():
    sightings = [obs("m1", "c1", 0), obs("m2", "c2", 20), obs("m3", "c3", 41)]
    report = detect_patterns(sightings)
    assert len(report.patterns) == 1
    p = report.patterns[0]
    assert p.signature_hash == "drone-a"
    assert p.members == ["m1", "m2", "m3"]
    assert p.cells == ["c1", "c2", "c3"]
    assert p.first_seen == BASE
    assert p.last_seen == BASE + timedelta(hours=41)
    assert p.observation_ids == [s.observation_id for s in sightings]


def test_one_member_alone_is_not_a_pattern():
    assert detect_patterns([obs("m1", "c1", 0), obs("m1", "c2", 5)]).patterns == []


def test_one_cell_is_not_a_pattern():
    assert detect_patterns([obs("m1", "c1", 0), obs("m2", "c1", 5)]).patterns == []


def test_too_far_apart_is_not_a_pattern():
    assert detect_patterns([obs("m1", "c1", 0), obs("m2", "c2", 73)]).patterns == []


def test_window_edge_is_inclusive():
    assert len(detect_patterns([obs("m1", "c1", 0), obs("m2", "c2", 72)]).patterns) == 1


def test_different_drones_never_combine():
    sightings = [obs("m1", "c1", 0, sig="drone-a"), obs("m2", "c2", 1, sig="drone-b")]
    assert detect_patterns(sightings).patterns == []


def test_unsorted_input_same_result():
    sightings = [obs("m3", "c3", 41), obs("m1", "c1", 0), obs("m2", "c2", 20)]
    p = detect_patterns(sightings).patterns[0]
    assert p.first_seen == BASE
    assert p.observation_ids == [sightings[1].observation_id, sightings[2].observation_id,
                                 sightings[0].observation_id]


def test_two_trips_give_two_patterns():
    week = 24 * 7
    sightings = [obs("m1", "c1", 0), obs("m2", "c2", 3),
                 obs("m1", "c1", week), obs("m3", "c3", week + 3)]
    report = detect_patterns(sightings)
    assert [p.first_seen for p in report.patterns] == [BASE, BASE + timedelta(hours=week)]


def test_window_that_does_not_qualify_moves_on_by_one():
    # 0 h and 80 h are too far apart, but 80 h and 100 h make a pattern.
    sightings = [obs("m1", "c1", 0), obs("m1", "c1", 80), obs("m2", "c2", 100)]
    p = detect_patterns(sightings).patterns[0]
    assert p.first_seen == BASE + timedelta(hours=80)
```

- [ ] **Step 2: Run the tests and check that the new ones fail**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: the tests that expect a pattern fail with `IndexError` or `assert 0 == 1`. The tests that expect `[]` already pass, which is fine at this point.

- [ ] **Step 3: Write the rule in `detect_patterns`**

The test names fix most of the behaviour. Scan in this order:

```
group the signed observations by signature_hash
for each drone, sort its sightings by time_bucket
    i = 0
    while i < len(sightings):
        in_window = sightings from i whose time_bucket - sightings[i].time_bucket <= window
        if distinct members >= min_members and distinct cells >= min_cells:
            record a Pattern from in_window; i = index after the last one in in_window
        else:
            i += 1
sort all patterns by first_seen
```

For now `explanation` can be `""`. Task 3 fills it in.

- [ ] **Step 4: Run the tests and check that they pass**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: 11 passed

- [ ] **Step 5: Lint and commit**

```bash
uv run ruff format . && uv run ruff check .
git add tests/test_patterns.py src/ddh/patterns.py
git commit -m "Detect same drone across members and cells within a window"
```

---

### Task 3: The explanation, and thresholds as settings

**Files:**
- Modify: `src/ddh/patterns.py`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Consumes: everything from Tasks 1 and 2
- Produces: `Pattern.explanation`, filled in. This sentence is what the dashboard and the jury see.

- [ ] **Step 1: Add the failing tests**

```python
def test_explanation_says_how_it_was_found():
    sightings = [obs("m1", "c1", 0, sig="a3f9c2e8"), obs("m2", "c2", 20, sig="a3f9c2e8"),
                 obs("m3", "c3", 41, sig="a3f9c2e8")]
    p = detect_patterns(sightings).patterns[0]
    assert p.explanation == (
        "Drone a3f9c2 seen by 3 members in 3 cells over 41 h "
        "(rule: ≥2 members, ≥2 cells within 72 h)."
    )


def test_thresholds_are_settings():
    sightings = [obs("m1", "c1", 0), obs("m2", "c2", 20)]
    assert detect_patterns(sightings, min_members=3).patterns == []
    assert detect_patterns(sightings, window=timedelta(hours=12)).patterns == []
    p = detect_patterns(sightings, window=timedelta(hours=24)).patterns[0]
    assert p.explanation.endswith("(rule: ≥2 members, ≥2 cells within 24 h).")
```

- [ ] **Step 2: Run the tests and check that `test_explanation_says_how_it_was_found` fails**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: 1 failed, with an assertion comparing `''` to the sentence. `test_thresholds_are_settings` fails on its last line.

- [ ] **Step 3: Build the sentence when you create each `Pattern`**

The hash is shortened to its first 6 characters. Hours are whole hours, rounded down: `(last_seen - first_seen)` for the span and `window` for the rule.

- [ ] **Step 4: Run the tests and check that they pass**

Run: `uv run pytest tests/test_patterns.py -v`
Expected: 13 passed

- [ ] **Step 5: Lint, commit and push**

```bash
uv run ruff format . && uv run ruff check .
git add tests/test_patterns.py src/ddh/patterns.py
git commit -m "Explain each pattern and make thresholds settings"
git push -u origin feature/pattern-detection
```
