"""Cross-site pattern detection: the same drone seen by several members in several cells.

Works on SharedObservation only, so it never sees anything a member didn't share.
"""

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
    skipped = sum(
        1 for o in observations if o.signature_hash is None
    )  # your count of observations whose signature_hash is None
    return PatternReport(patterns=[], skipped_unsigned=skipped)
