"""Cross-site pattern detection: the same drone seen by several members in several cells.

Works on SharedObservation only, so it never sees anything a member didn't share.
"""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ddh.contract import SharedObservation

DEFAULT_WINDOW = timedelta(hours=72)


class Pattern(BaseModel):
    """One drone seen by enough members, in enough cells, within one window."""

    model_config = ConfigDict(frozen=True)

    signature_hash: str
    members: list[str]
    cells: list[str]
    first_seen: datetime
    last_seen: datetime
    observation_ids: list[UUID]
    explanation: str


class PatternReport(BaseModel):
    """What detect_patterns returns."""

    patterns: list[Pattern]
    skipped_unsigned: int


def detect_patterns(
    observations: Iterable[SharedObservation],
    *,
    window: timedelta = DEFAULT_WINDOW,
    min_members: int = 2,
    min_cells: int = 2,
) -> PatternReport:
    """Find drones seen by at least `min_members` members in `min_cells` cells within `window`."""
    skipped = 0
    by_drone: dict[str, list[SharedObservation]] = defaultdict(list)
    for o in observations:
        if o.signature_hash is None:
            skipped += 1
        else:
            by_drone[o.signature_hash].append(o)

    patterns: list[Pattern] = []
    for signature, sightings in by_drone.items():
        sightings.sort(key=lambda o: o.time_bucket)

        # 2. Scan this drone's sightings with a window.
        i = 0
        while i < len(sightings):
            start = sightings[i].time_bucket
            end = i
            while end < len(sightings) and sightings[end].time_bucket - start <= window:
                end += 1
            group = sightings[i:end]

            members = {o.member for o in group}
            cells = {o.cell for o in group}

            if len(members) >= min_members and len(cells) >= min_cells:
                span_h = (group[-1].time_bucket - group[0].time_bucket) // timedelta(hours=1)
                window_h = window // timedelta(hours=1)
                explanation = (
                    f"Drone {signature[:6]} seen by {len(members)} members in {len(cells)} cells "
                    f"over {span_h} h (rule: ≥{min_members} members, ≥{min_cells} cells "
                    f"within {window_h} h)."
                )
                patterns.append(
                    Pattern(
                        signature_hash=signature,
                        members=sorted(members),
                        cells=sorted(cells),
                        first_seen=group[0].time_bucket,
                        last_seen=group[-1].time_bucket,
                        observation_ids=[o.observation_id for o in group],
                        explanation=explanation,
                    )
                )
                i = end
            else:
                i += 1

    patterns.sort(key=lambda p: p.first_seen)
    return PatternReport(patterns=patterns, skipped_unsigned=skipped)
