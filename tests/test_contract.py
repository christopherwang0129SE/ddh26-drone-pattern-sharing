from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ddh.contract import (
    BUCKET_MINUTES,
    Confidence,
    DroneClass,
    Heading,
    RawDetection,
    SharedObservation,
)


def shared_obs_fields(**overrides):
    fields = {
        "observation_id": uuid4(),
        "member": "member-a",
        "cell": "851f9ac3fffffff",
        "time_bucket": datetime(2026, 12, 14, 10, 15, tzinfo=UTC),
        "drone_class": "multirotor",
        "signature_hash": "3f2a9c",
        "heading": "NE",
        "confidence": "high",
        "sig": "signature-bytes",
    }
    fields.update(overrides)
    return fields


def raw_detection_fields(**overrides):
    fields = {
        "detection_id": "det-1",
        "org_id": "substation-north",
        "sensor_id": "rf-03",
        "sensor_type": "rf",
        "timestamp": datetime(2026, 12, 14, 10, 17, 42, tzinfo=UTC),
        "lat": 59.33,
        "lon": 18.06,
        "alt_m": 120.0,
        "signature": "remote-id:ABC123",
        "drone_class": "multirotor",
        "confidence": 0.8,
    }
    fields.update(overrides)
    return fields


def test_bucket_is_15_minutes():
    assert BUCKET_MINUTES == 15


def test_valid_shared_observation_parses():
    obs = SharedObservation(**shared_obs_fields())
    assert obs.drone_class is DroneClass.MULTIROTOR
    assert obs.heading is Heading.NE
    assert obs.confidence is Confidence.HIGH


@pytest.mark.parametrize("raw_field", ["lat", "lon", "sensor_id", "sensor_type", "alt_m"])
def test_shared_observation_rejects_raw_fields(raw_field):
    with pytest.raises(ValidationError):
        SharedObservation(**shared_obs_fields(**{raw_field: 1}))


def test_shared_observation_is_immutable():
    obs = SharedObservation(**shared_obs_fields())
    with pytest.raises(ValidationError):
        obs.cell = "another-cell"


def test_time_bucket_must_be_utc_aware():
    with pytest.raises(ValidationError):
        SharedObservation(**shared_obs_fields(time_bucket=datetime(2026, 12, 14, 10, 15)))


def test_time_bucket_rejects_non_utc_offset():
    cet = timezone(timedelta(hours=1))
    with pytest.raises(ValidationError):
        SharedObservation(
            **shared_obs_fields(time_bucket=datetime(2026, 12, 14, 11, 15, tzinfo=cet))
        )


@pytest.mark.parametrize(
    "bucket",
    [
        datetime(2026, 12, 14, 10, 7, tzinfo=UTC),
        datetime(2026, 12, 14, 10, 15, 30, tzinfo=UTC),
        datetime(2026, 12, 14, 10, 15, 0, 500, tzinfo=UTC),
    ],
)
def test_time_bucket_must_align_to_15_minutes(bucket):
    with pytest.raises(ValidationError):
        SharedObservation(**shared_obs_fields(time_bucket=bucket))


def test_unknown_heading_rejected():
    with pytest.raises(ValidationError):
        SharedObservation(**shared_obs_fields(heading="NNE"))


def test_heading_and_signature_hash_optional():
    obs = SharedObservation(**shared_obs_fields(heading=None, signature_hash=None))
    assert obs.heading is None
    assert obs.signature_hash is None


def test_valid_raw_detection_parses():
    det = RawDetection(**raw_detection_fields())
    assert det.drone_class is DroneClass.MULTIROTOR


def test_raw_detection_confidence_range():
    with pytest.raises(ValidationError):
        RawDetection(**raw_detection_fields(confidence=1.5))
