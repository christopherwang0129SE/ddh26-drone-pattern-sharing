# Repo Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the team a repo they can start building in tomorrow. It needs a one-command setup, the shared data contract in code, a running hub stub, CI on every pull request, and one GitHub issue per workstream.

**Architecture:** A single Python package `ddh` under `src/`, with one subpackage per workstream added later. The data contract lives in `ddh/contract.py`, and every workstream imports from it. The hub is a FastAPI app in `ddh/hub/app.py`.

**Tech Stack:** Python 3.12, uv, FastAPI, pydantic v2, pytest, ruff, GitHub Actions.

**Spec:** `docs/design.md`

## Global Constraints

- Python `>=3.12`, pinned via `.python-version` = `3.12`.
- Simulation only: no code that transmits, jams or intercepts radio.
- Shared observations carry only: `observation_id, member, cell, time_bucket, drone_class, signature_hash, heading, confidence, sig`.
- `drone_class` ∈ `multirotor | fixed_wing | unknown`; `confidence` ∈ `low | medium | high`; `heading` is one of 8 sectors `N NE E SE S SW W NW`.
- `time_bucket` is the start of a 15-minute window, timezone-aware UTC.
- `main` must always pass CI.

## Review Focus

1. A raw field (`lat`, `lon`, `sensor_id`, `sensor_type`, `alt_m`) is sent inside a shared observation. The contract must reject it, not silently drop it (Task 2 test).
2. A `time_bucket` that is naive (no timezone) or not aligned to :00/:15/:30/:45 must be rejected (Task 2 tests).
3. An empty batch POSTed to the hub returns `{"accepted": 0}` and does not error (Task 3 test).
4. A teammate with an older system Python (macOS ships 3.9) gets 3.12 automatically through uv (Task 1 verification with `uv run python --version`).
5. A pull request with lint errors must fail CI visibly (Task 4 verification).

---

### Task 1: Python project skeleton

**Files:**
- Create: `pyproject.toml`, `.python-version`, `.gitignore`, `src/ddh/__init__.py`, `tests/test_smoke.py`

**Interfaces:**
- Produces: importable package `ddh` with `ddh.__version__ == "0.1.0"`; commands `uv sync`, `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`

- [ ] **Step 1:** Install uv on this machine: `brew install uv`. Verify: `uv --version` prints a version.
- [ ] **Step 2:** Write `tests/test_smoke.py`:

```python
import ddh

def test_package_imports():
    assert ddh.__version__ == "0.1.0"
```

- [ ] **Step 3:** Create `pyproject.toml`: project `ddh`, version `0.1.0`, `requires-python = ">=3.12"`, src layout (hatchling build backend), dependencies `fastapi`, `pydantic>=2`, `uvicorn`, `h3>=4`. Add a dev dependency group with `pytest`, `httpx`, `ruff`. Ruff `line-length = 100`, lint rules `E, F, I, UP, B`. Create `.python-version` containing `3.12` and a Python `.gitignore` (include `.venv/`, `__pycache__/`, `*.db`, `.DS_Store`, `.env`).
- [ ] **Step 4:** Create `src/ddh/__init__.py` with `__version__ = "0.1.0"`.
- [ ] **Step 5:** Run `uv sync && uv run python --version && uv run pytest -q`. Expected: `Python 3.12.x`, `1 passed`. Commit `uv.lock` along with the rest.
- [ ] **Step 6:** Commit: `git add pyproject.toml uv.lock .python-version .gitignore src tests && git commit -m "Add Python project skeleton"`

### Task 2: Shared data contract

**Files:**
- Create: `src/ddh/contract.py`, `tests/test_contract.py`

**Interfaces:**
- Produces:
  - `DroneClass(StrEnum)`: `MULTIROTOR="multirotor"`, `FIXED_WING="fixed_wing"`, `UNKNOWN="unknown"`
  - `Confidence(StrEnum)`: `LOW`, `MEDIUM`, `HIGH` (lower-case values)
  - `Heading(StrEnum)`: `N, NE, E, SE, S, SW, W, NW`
  - `RawDetection(BaseModel)`: `detection_id: str, org_id: str, sensor_id: str, sensor_type: str, timestamp: datetime, lat: float, lon: float, alt_m: float, signature: str | None, drone_class: DroneClass, confidence: float` (0–1)
  - `SharedObservation(BaseModel, extra="forbid", frozen=True)`: `observation_id: UUID, member: str, cell: str, time_bucket: datetime, drone_class: DroneClass, signature_hash: str | None, heading: Heading | None, confidence: Confidence, sig: str`
  - `BUCKET_MINUTES = 15`

- [ ] **Step 1: Write the failing tests** in `tests/test_contract.py`:
  - `test_valid_shared_observation_parses`: builds one with `time_bucket=datetime(2026,12,14,10,15,tzinfo=UTC)` and checks `obs.drone_class is DroneClass.MULTIROTOR`.
  - `test_shared_observation_rejects_raw_fields`: for each of `lat, lon, sensor_id, sensor_type, alt_m`, adding the field raises `ValidationError`.
  - `test_time_bucket_must_be_utc_aware`: a naive datetime raises `ValidationError`.
  - `test_time_bucket_must_align_to_15_minutes`: `10:07` raises, and `seconds=30` raises.
  - `test_raw_detection_confidence_range`: `confidence=1.5` raises.
- [ ] **Step 2:** Run `uv run pytest tests/test_contract.py -q`. Expected: FAIL (`ModuleNotFoundError: ddh.contract`).
- [ ] **Step 3:** Implement `src/ddh/contract.py` with the models above. Use a pydantic `field_validator` on `time_bucket` for the UTC check (`tzinfo` present and `utcoffset() == 0`) and the alignment check (`minute % 15 == 0`, `second == microsecond == 0`). Give each model a short docstring saying which side of the organization boundary it lives on.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add src/ddh/contract.py tests/test_contract.py && git commit -m "Add shared data contract"`

### Task 3: Hub stub

**Files:**
- Create: `src/ddh/hub/__init__.py`, `src/ddh/hub/app.py`, `tests/test_hub.py`

**Interfaces:**
- Consumes: `SharedObservation` from Task 2
- Produces: `app: FastAPI` in `ddh.hub.app`; `GET /health -> {"status": "ok"}`; `POST /observations` body `list[SharedObservation]` returns `{"accepted": int}`; observations kept in an in-memory list (workstream 3 replaces it with storage). Run with `uv run uvicorn ddh.hub.app:app --reload`.

- [ ] **Step 1: Write the failing tests** with `fastapi.testclient.TestClient`:
  - `test_health`: response is 200 with `{"status": "ok"}`.
  - `test_post_observations_counts`: two valid observations return `{"accepted": 2}`.
  - `test_post_empty_batch`: `[]` returns 200 with `{"accepted": 0}`.
  - `test_post_with_raw_field_rejected`: an observation containing `lat` returns 422.
- [ ] **Step 2:** Run `uv run pytest tests/test_hub.py -q`. Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `src/ddh/hub/app.py`.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: all pass. Then start uvicorn and `curl localhost:8000/health`. Expected: `{"status":"ok"}`. Stop the server.
- [ ] **Step 5:** Commit: `git add src/ddh/hub tests/test_hub.py && git commit -m "Add hub stub with health and observations endpoints"`

### Task 4: CI on GitHub Actions

**Files:**
- Create: `.github/workflows/ci.yml`

- [ ] **Step 1:** Write the workflow. It runs on `push` to `main` and on `pull_request`, on `ubuntu-latest`, with `astral-sh/setup-uv`, then `uv sync`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest -q`.
- [ ] **Step 2:** Locally run `uv run ruff check . && uv run ruff format --check .`. Expected: no findings. Fix any findings with `uv run ruff format .`.
- [ ] **Step 3:** Commit and push: `git add .github && git commit -m "Add CI" && git push`.
- [ ] **Step 4:** Run `gh run watch --exit-status`. Expected: the run succeeds.
- [ ] **Step 5 (Review Focus 5):** On a throwaway branch, add an unused import, push it and open a draft PR. Check with `gh pr checks` that CI fails, then close the PR and delete the branch.

### Task 5: Team workflow docs and GitHub issues

**Files:**
- Create: `README.md`, `CONTRIBUTING.md`, `.github/pull_request_template.md`

- [ ] **Step 1:** `README.md` contains a one-paragraph pitch (from the design's demo story), the challenge text, a link to `docs/design.md`, and a quick start: install uv, `uv sync`, `uv run pytest`, `uv run uvicorn ddh.hub.app:app --reload`. It ends with a table of the five workstreams that links each to its issue (the issues are created in Step 4, so fill the links in then).
- [ ] **Step 2:** `CONTRIBUTING.md` sets out the team rules. Branch per task (`ws<N>/<short-name>`). Small PRs into `main`, with at least one teammate review. CI must pass. Contract changes in `ddh/contract.py` get announced to the whole team first. Each workstream gets its own subpackage `src/ddh/<area>/` and its own tests in `tests/<area>/`.
- [ ] **Step 3:** The PR template has three parts: what changed, how it was tested, and whether it touches the contract (yes/no).
- [ ] **Step 4:** Create labels `ws1-scenarios`, `ws2-sanitizer`, `ws3-hub`, `ws4-trust`, `ws5-scorecard-dashboard` and `contract` with `gh label create`. Create one issue per workstream with `gh issue create`. Each issue body has the workstream description from `docs/design.md`, its first concrete deliverable and the files it owns. Leave the issues unassigned so the team can assign them.
- [ ] **Step 5:** Commit and push the docs. Verify that `gh issue list` shows 5 issues and that CI is green.

### Handover (manual, for the repo owner)

- Add teammates: `gh api -X PUT repos/christopherwang0129SE/ddh26-drone-pattern-sharing/collaborators/<github-username> -f permission=push`, or use Settings → Collaborators on GitHub.
- Branch protection on a private repo needs GitHub Pro or Team. On a free account, rely on the CONTRIBUTING rule that changes go through a PR.
