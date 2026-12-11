"""Request and response shapes. FastAPI publishes these at /docs."""

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ---- auth and profile


class Credentials(BaseModel):
    # A simple shape check: strict validators reject the reserved .test demo domain.
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=128)


class Profile(BaseModel):
    email: str
    first_name: str
    last_name: str
    birth_date: str
    sex: str
    zip: str


# ---- patient data


class Observation(BaseModel):
    code: str
    display_name: str
    value: float
    unit: str
    effective_date: str


class ObservationType(BaseModel):
    code: str
    display_name: str
    unit: str
    n_readings: int
    latest_value: float
    latest_date: str


class Encounter(BaseModel):
    encounter_date: str
    encounter_type: str
    reason: str
    provider_name: str


class AccessLogEntry(BaseModel):
    accessed_at: str
    actor: str
    resource: str


class Exposure(BaseModel):
    status: Literal["ok", "insufficient_data"]
    code: str
    display_name: str
    unit: str
    method: Literal["trapezoid"] = "trapezoid"
    from_date: str | None
    to_date: str | None
    n_points: int
    duration_years: float | None
    cumulative: float | None
    cumulative_unit: str
    time_weighted_average: float | None
    simple_average: float | None  # plain mean of readings, to compare against


class YearlyAverage(BaseModel):
    year: int
    time_weighted_average: float
    n_readings: int


class YearlyAverages(BaseModel):
    status: Literal["ok", "insufficient_data"]
    code: str
    display_name: str
    unit: str
    years: list[YearlyAverage]


# ---- providers


class Insurance(BaseModel):
    name: str
    status: Literal["accepts", "may_accept", "in_network"]
    source: Literal["cms", "demo"]


class Specialty(BaseModel):
    id: str
    name: str


class Provider(BaseModel):
    npi: str
    name: str
    credential: str
    specialty: Specialty
    address: str
    city: str
    state: str
    zip: str
    phone: str
    distance_miles: float | None
    insurance: list[Insurance]


# ---- live readings from a wearable


class LiveReadingIn(BaseModel):
    # Outside 25-240 bpm is a bad read from the strap, not a heart rate.
    bpm: int = Field(ge=25, le=240)
    source: Literal["strap", "simulated"] = "strap"


class LiveReading(BaseModel):
    recorded_at: str
    bpm: int
    source: Literal["strap", "simulated"]


class LiveChartPoint(BaseModel):
    recorded_at: str
    bpm: int  # after cleaning: what the engine uses
    segment: int  # readings in different segments have a gap between them: don't join them
    spike_bpm: int | None = None  # the raw value, if the engine removed it as a sensor spike


class LiveCurvePoint(BaseModel):
    recorded_at: str
    bpm: float


class LiveRecovery(BaseModel):
    """Heart-rate recovery after the most recent exercise peak, from the C++ engine."""
    # no_exercise: no peak yet. in_progress: a peak, but less than needed_seconds after it.
    # unclear: enough time, but the readings don't show a clean fall. band_moved: the
    # readings fell faster than a heart can slow down, so no number is shown. ok: fitted.
    status: Literal["no_exercise", "in_progress", "unclear", "band_moved", "ok"]
    needed_seconds: float
    peak_at: str | None = None
    peak_bpm: float | None = None
    seconds_since_peak: float | None = None
    peak_at_start: bool = False  # the recording starts at the peak: the climb wasn't recorded
    # The fitted curve: bpm(t) = resting_bpm + amplitude_bpm * exp(-t / tau_seconds)
    resting_bpm: float | None = None
    resting_bpm_se: float | None = None  # standard errors: how sure the fit is
    amplitude_bpm: float | None = None
    tau_seconds: float | None = None
    tau_seconds_se: float | None = None
    hrr60: float | None = None  # drop in the first 60 s, from the fitted curve
    hrr60_measured: float | None = None  # the same, measured, once 60 s have passed
    r_squared: float | None = None
    rmse: float | None = None
    n_points: int | None = None
    iterations: int | None = None
    curve: list[LiveCurvePoint] = []


class LiveSummary(BaseModel):
    status: Literal["ok", "insufficient_data"]
    window_minutes: int
    n_points: int
    latest: LiveReading | None
    duration_minutes: float | None  # time covered by readings, gaps left out
    time_weighted_average: float | None  # from the C++ engine (trapezoid rule, gaps skipped)
    simple_average: float | None  # plain mean of readings, to compare against
    gap_seconds: float  # a silence longer than this is a gap (the strap lost contact)
    gaps: int  # gaps skipped in this session
    spikes_removed: int  # sensor spikes the Hampel filter replaced
    readings: list[LiveChartPoint]
    recovery: LiveRecovery
