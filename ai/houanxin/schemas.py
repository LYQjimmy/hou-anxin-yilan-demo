"""Configuration and versioned event contract; timestamps are timezone-aware."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Any
from uuid import NAMESPACE_URL, uuid5

SCHEMA_VERSION = "1.0"
STATUSES = frozenset({"registered", "arrived", "waiting", "called", "in_service",
                      "overdue", "cancelled", "left", "completed", "session_closed"})
TERMINAL = frozenset({"cancelled", "left", "completed", "session_closed"})


def aware(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("A timezone-aware datetime is required")
    return value.astimezone(timezone.utc)


def stamp(value: datetime) -> str:
    return aware(value).isoformat(timespec="microseconds")


def parse_time(value: str) -> datetime:
    return aware(datetime.fromisoformat(value))


def finite(value: float, name: str, *, positive: bool = False) -> None:
    if not math.isfinite(value) or value < 0 or (positive and value == 0):
        raise ValueError(f"Invalid {name}")


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False, default=lambda item: stamp(item) if isinstance(item, datetime) else asdict(item))


@dataclass(frozen=True)
class DoctorConfig:
    doctor_id: str
    mean_minutes: float = 5.0
    std_minutes: float = 1.5
    distribution: str = "gamma"
    historical_mean_minutes: float = 5.0

    def __post_init__(self) -> None:
        if not self.doctor_id or self.distribution not in {"gamma", "lognormal"}:
            raise ValueError("Invalid doctor/distribution")
        finite(self.mean_minutes, "mean", positive=True)
        finite(self.std_minutes, "std")
        finite(self.historical_mean_minutes, "historical mean", positive=True)


@dataclass(frozen=True)
class PatientPlan:
    encounter_id: str
    ticket: int
    appointment_at: datetime
    arrived_at: datetime | None
    check_in_at: datetime | None
    registration_type: str = "appointment"
    priority: int = 0
    miss_first_call: bool = False  # private simulation truth, never a feature/event registration field
    recheck_delay_minutes: float | None = None

    def __post_init__(self) -> None:
        if not self.encounter_id or not isinstance(self.ticket, int) or self.ticket <= 0:
            raise ValueError("Invalid encounter/ticket")
        if self.registration_type not in {"appointment", "walk_in"} or self.priority < 0:
            raise ValueError("Invalid registration type/priority")
        aware(self.appointment_at)
        if self.recheck_delay_minutes is not None:
            finite(self.recheck_delay_minutes, "recheck delay", positive=True)
        if self.arrived_at is not None:
            aware(self.arrived_at)
        if self.check_in_at is not None:
            aware(self.check_in_at)
            if self.arrived_at is None or self.check_in_at < self.arrived_at:
                raise ValueError("Check-in cannot precede arrival")


@dataclass(frozen=True)
class Action:
    at: datetime
    kind: str
    encounter_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        aware(self.at)
        if self.kind not in {"pause", "resume", "recheck_in", "priority", "mass_check_in",
                             "close", "cancel", "depart", "change_doctor", "delay"}:
            raise ValueError(f"Unknown action: {self.kind}")


@dataclass(frozen=True)
class SessionConfig:
    clinic_id: str
    department: str
    session_id: str
    period: str
    scheduled_start: datetime
    actual_start: datetime
    doctors: tuple[DoctorConfig, ...]
    room_doctor_ids: tuple[str, ...]
    transmission_delay_seconds: float = 0.0
    event_delays: tuple[tuple[str, float], ...] = ()

    @property
    def room_count(self) -> int:
        return len(self.room_doctor_ids)

    def __post_init__(self) -> None:
        aware(self.scheduled_start)
        aware(self.actual_start)
        ids = [d.doctor_id for d in self.doctors]
        if not all((self.clinic_id, self.department, self.session_id, self.period)):
            raise ValueError("Session identifiers are required")
        if len(set(ids)) != len(ids) or not self.room_count:
            raise ValueError("Unique doctors and at least one room are required")
        if len(set(self.room_doctor_ids)) != self.room_count or not set(self.room_doctor_ids) <= set(ids):
            raise ValueError("Each room must have a distinct configured doctor")
        if self.actual_start < self.scheduled_start:
            raise ValueError("Actual start precedes scheduled start")
        finite(self.transmission_delay_seconds, "transmission delay")
        if len(dict(self.event_delays)) != len(self.event_delays):
            raise ValueError("Duplicate event delay")
        for _, delay in self.event_delays:
            finite(delay, "event delay")


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    session: SessionConfig
    patients: tuple[PatientPlan, ...]
    actions: tuple[Action, ...] = ()

    def __post_init__(self) -> None:
        if not self.scenario_id:
            raise ValueError("scenario_id is required")
        if len({p.encounter_id for p in self.patients}) != len(self.patients):
            raise ValueError("Duplicate encounter_id")
        if len({p.ticket for p in self.patients}) != len(self.patients):
            raise ValueError("Duplicate ticket in session")

    def run_id(self, seed: int) -> str:
        digest = hashlib.sha256(canonical({"scenario": self, "seed": seed, "version": SCHEMA_VERSION}).encode()).hexdigest()
        return str(uuid5(NAMESPACE_URL, "houanxin-synthetic:" + digest))


@dataclass(frozen=True)
class Event:
    run_id: str
    scenario_id: str
    session_id: str
    encounter_id: str | None
    event_id: str
    event_type: str
    occurred_at: str
    recorded_at: str
    event_sequence: int
    event_payload: dict[str, Any]
    data_origin: str = "synthetic"
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.data_origin != "synthetic" or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported event source/schema")
        if not all((self.run_id, self.scenario_id, self.session_id, self.event_type)):
            raise ValueError("Event identity fields are required")
        if self.event_sequence < 1 or parse_time(self.recorded_at) < parse_time(self.occurred_at):
            raise ValueError("Invalid event sequence/time")
        expected_id = str(uuid5(NAMESPACE_URL, f"houanxin:{self.run_id}:{self.event_sequence}"))
        if self.event_id != expected_id:
            raise ValueError("Event identity does not match run/sequence")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
