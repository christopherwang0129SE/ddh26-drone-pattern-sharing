"""The shared data contract. Every workstream imports its types from here.

Two shapes of data cross the code base:

- ``RawDetection`` stays inside one organization and holds everything its sensors know.
- ``SharedObservation`` is the only thing an organization sends to the hub. It carries
  nothing that reveals where sensors are, what they can see or exactly when a site is busy.

Changing this file changes what every team member builds against: announce it first.
"""

from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

BUCKET_MINUTES = 15


class DroneClass(StrEnum):
    MULTIROTOR = "multirotor"
    FIXED_WING = "fixed_wing"
    UNKNOWN = "unknown"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Heading(StrEnum):
    N = "N"
    NE = "NE"
    E = "E"
    SE = "SE"
    S = "S"
    SW = "SW"
    W = "W"
    NW = "NW"


class RawDetection(BaseModel):
    """One detection as an organization's own sensors record it.

    Inside the organization boundary only: never send this to the hub.
    """

    detection_id: str
    org_id: str
    sensor_id: str
    sensor_type: str
    timestamp: datetime
    lat: float
    lon: float
    alt_m: float
    signature: str | None
    drone_class: DroneClass
    confidence: float = Field(ge=0.0, le=1.0)


class SharedObservation(BaseModel):
    """A sanitized observation, the only data that crosses the organization boundary.

    Unknown fields are rejected rather than dropped, so a raw field that slips through
    the sanitizer fails loudly instead of leaking silently.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    observation_id: UUID
    member: str
    cell: str
    time_bucket: datetime
    drone_class: DroneClass
    signature_hash: str | None
    heading: Heading | None
    confidence: Confidence
    sig: str

    @field_validator("time_bucket")
    @classmethod
    def _bucket_is_utc_and_aligned(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("time_bucket must be timezone-aware UTC")
        if value.minute % BUCKET_MINUTES or value.second or value.microsecond:
            raise ValueError(f"time_bucket must start a {BUCKET_MINUTES}-minute window")
        return value
