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
    assert p.observation_ids == [
        sightings[1].observation_id,
        sightings[2].observation_id,
        sightings[0].observation_id,
    ]


def test_two_trips_give_two_patterns():
    week = 24 * 7
    sightings = [
        obs("m1", "c1", 0),
        obs("m2", "c2", 3),
        obs("m1", "c1", week),
        obs("m3", "c3", week + 3),
    ]
    report = detect_patterns(sightings)
    assert [p.first_seen for p in report.patterns] == [BASE, BASE + timedelta(hours=week)]


def test_window_that_does_not_qualify_moves_on_by_one():
    # 0 h and 80 h are too far apart, but 80 h and 100 h make a pattern.
    sightings = [obs("m1", "c1", 0), obs("m1", "c1", 80), obs("m2", "c2", 100)]
    p = detect_patterns(sightings).patterns[0]
    assert p.first_seen == BASE + timedelta(hours=80)


def test_explanation_says_how_it_was_found():
    sightings = [
        obs("m1", "c1", 0, sig="a3f9c2e8"),
        obs("m2", "c2", 20, sig="a3f9c2e8"),
        obs("m3", "c3", 41, sig="a3f9c2e8"),
    ]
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
