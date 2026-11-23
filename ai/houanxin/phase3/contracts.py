from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictInt, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Login(StrictModel):
    role: Literal["hospital", "simulation"]
    token: SecretStr = Field(min_length=24, max_length=200)


class Revision(StrictModel):
    command_id: UUID
    expected_run_id: UUID
    expected_version: StrictInt = Field(ge=1)


class ClinicalCommand(Revision):
    operation: Literal["check_in", "call_next", "overdue", "recheck_in", "cancel", "start_service", "finish_service", "pause", "resume"]
    encounter_id: str | None = Field(default=None, min_length=1, max_length=160)

    @model_validator(mode="after")
    def patient_required(self):
        need = self.operation not in {"call_next", "pause", "resume"}
        if need != (self.encounter_id is not None):
            raise ValueError("This operation requires exactly its documented patient selection")
        return self


class ControlCommand(Revision):
    operation: Literal["start", "pause", "resume", "speed", "step", "reset", "mode"]
    speed: Literal[1, 5, 10] | None = None
    seconds: float | None = Field(default=None, gt=0, le=600)
    dispatch_mode: Literal["manual", "automatic"] | None = None

    @model_validator(mode="after")
    def parameters(self):
        allowed = {"start": {"dispatch_mode"}, "resume": {"dispatch_mode"}, "pause": set(),
                   "speed": {"speed"}, "step": {"seconds"}, "reset": set(), "mode": {"dispatch_mode"}}[self.operation]
        supplied = {k for k in ("speed", "seconds", "dispatch_mode") if getattr(self, k) is not None}
        if not supplied <= allowed or self.operation in {"speed", "mode"} and supplied != allowed:
            raise ValueError("Unexpected or missing control parameters")
        return self


class EventCommand(Revision):
    kind: Literal["delay_open", "pause", "resume", "priority", "overdue", "recheck_in", "mass_check_in", "close", "transmission_delay", "change_doctor"]
    encounter_id: str | None = Field(default=None, min_length=1, max_length=160)
    encounter_ids: list[str] | None = Field(default=None, min_length=1, max_length=60)
    doctor_id: str | None = Field(default=None, min_length=1, max_length=80)
    minutes: float | None = Field(default=None, gt=0, le=60)
    seconds: float | None = Field(default=None, ge=0, le=300)

    @model_validator(mode="after")
    def parameters(self):
        expected = {"delay_open": {"minutes"}, "transmission_delay": {"seconds"}, "change_doctor": {"doctor_id"},
                    "priority": {"encounter_id"}, "overdue": {"encounter_id"}, "recheck_in": {"encounter_id"},
                    "mass_check_in": {"encounter_ids"}, "pause": set(), "resume": set(), "close": set()}[self.kind]
        supplied = {k for k in ("encounter_id", "encounter_ids", "doctor_id", "minutes", "seconds") if getattr(self, k) is not None}
        if supplied != expected:
            raise ValueError("Unexpected or missing event parameters")
        if self.encounter_ids and len(set(self.encounter_ids)) != len(self.encounter_ids):
            raise ValueError("Duplicate patient selection")
        return self


class CreateSession(StrictModel):
    command_id: UUID
    clinic_id: str = Field(min_length=1, max_length=80)
    scenario: Literal["A", "B", "C"]
    seed: StrictInt = Field(default=42, ge=0, le=2147483647)


class Prediction(StrictModel):
    status: str
    minutes: float | None = None
    source: str
    model_version: str | None = None
    generated_at: str | None = None
    prediction_at: str | None = None
    state_version: int
    known_event_sequence: int
    previous_minutes: float | None = None
    delta_minutes: float | None = None
    previous_state_version: int | None = None
    previous_generated_at: str | None = None
    reason: str | None = None
    data_origin: Literal["synthetic"] = "synthetic"


class PatientView(StrictModel):
    encounter_id: str
    ticket: int
    status: str
    episode: int
    priority: int
    effective_ahead: int | None
    called_at: str | None
    checked_in_at: str | None = None
    service_started_at: str | None = None
    prediction: Prediction


class Notice(StrictModel):
    event_id: str
    event_sequence: int
    event_type: str
    occurred_at: str
    message: str


class SessionView(StrictModel):
    session_id: str
    run_id: str
    generation: int
    clinic_id: str
    scenario: str
    state_version: int
    known_event_sequence: int
    simulation_time: str
    generated_at: str
    expires_at: str
    control_status: str
    dispatch_mode: str
    speed: int
    opened: bool
    closed: bool
    paused: bool
    current_ticket: int | None
    active_ticket: int | None
    waiting_count: int
    checked_in_count: int
    overdue_count: int
    room_ids: list[str]
    stream_lag_seconds: float
    stale: bool
    doctor_ids: list[str]
    doctor_display: str
    available_doctors: list[str]
    patients: list[PatientView]
    queue: list[PatientView]
    notices: list[Notice]
    data_origin: Literal["synthetic"] = "synthetic"
