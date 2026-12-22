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
