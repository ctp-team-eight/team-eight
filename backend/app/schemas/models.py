"""Request and response shapes. FastAPI publishes these at /docs."""

from datetime import date
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, field_validator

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
    # For the fitness estimate. Height and weight are entered by the patient; without an entered
    # weight, the latest body-weight lab result is used (weight_source "lab_record").
    height_cm: float | None = None
    weight_kg: float | None = None
    weight_source: Literal["profile", "lab_record"] | None = None
    weight_date: str | None = None  # date of the lab result, when weight_source is lab_record


class ProfileUpdate(BaseModel):
    """PATCH /me: send only the fields to change. A field sent as null clears your entry:
    weight then falls back to your latest lab result, birth date and sex to your record."""
    birth_date: date | None = None
    sex: Literal["female", "male"] | None = None  # the two the fitness dataset records
    height_cm: float | None = Field(None, ge=100, le=250)
    weight_kg: float | None = Field(None, ge=25, le=300)

    @field_validator("birth_date")
    @classmethod
    def _birth_date_in_range(cls, value: date | None) -> date | None:
        if value is not None and not (date(1900, 1, 1) <= value <= date.today()):
            raise ValueError("Must be a past date after 1900.")
        return value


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
    # no_exercise: no peak yet, or the recording started at the peak (no climb seen). in_progress: a peak, but less than needed_seconds after it.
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
    # True once this result is saved to the recovery history (status ok only): the page can then
    # ask GET /me/fitness for the estimate.
    session_saved: bool = False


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


# ---- fitness estimate from heart-rate recovery (see docs/fitness-api.md)


class RecoverySession(BaseModel):
    """A recovery result the live page showed, saved once per recovery."""
    peak_at: str
    source: Literal["strap", "simulated", "demo"]
    peak_bpm: float
    hrr60: float  # drop in the first 60 s, bpm
    hrr60_kind: Literal["measured", "curve"]  # curve: the session ended before 60 s
    tau_seconds: float
    tau_seconds_se: float
    resting_bpm: float
    r_squared: float
    n_readings: int
    # The estimate when the result was saved, or null if the profile was incomplete then.
    vo2max_estimate: float | None
    vo2max_low: float | None
    vo2max_high: float | None
    model_version: str | None  # the model's training date, or "placeholder"


class FitnessProfile(BaseModel):
    age_years: float | None
    sex: str | None
    height_cm: float | None
    weight_kg: float | None
    weight_source: Literal["profile", "lab_record"] | None
    bmi: float | None


class VO2Estimate(BaseModel):
    vo2max: float
    low: float  # the range that held the true value `level` of the time in cross-validation
    high: float
    level: float  # 0.8 means an 80% range
    unit: str
    model: Literal["with_recovery", "non_exercise"]
    outside_training_range: list[str]  # features clamped to the range the model was trained on


class Percentile(BaseModel):
    metric: Literal["vo2max", "hrr60"]
    status: Literal["ok", "too_few_people", "no_age_band"]
    value: float
    unit: str
    sex: str
    age_band: str | None
    n_people: int | None
    percentile: int | None
    bound: Literal["below", "above"] | None  # beyond the table: "5th or below", "95th or above"
    caveat: str


class Percentiles(BaseModel):
    vo2max: Percentile | None
    hrr60: Percentile | None


class Trend(BaseModel):
    status: Literal["ok", "not_enough_sessions"]
    n_sessions: int
    needed_sessions: int
    metric: Literal["hrr60"]
    unit: str
    first_at: str | None
    last_at: str | None
    hrr60_start: float | None  # the trend line at the first and last session
    hrr60_end: float | None
    change_bpm: float | None
    change_percent: float | None
    per_week_bpm: float | None  # slope, with its 95% confidence interval
    per_week_low: float | None
    per_week_high: float | None
    direction: Literal["improving", "declining", "no_clear_change"] | None
    note: str


class Link(BaseModel):
    label: str
    href: str  # a page of this site, such as /providers?specialty=cardiology


class SourceRef(BaseModel):
    label: str
    url: str


class Recommendation(BaseModel):
    code: Literal["complete_profile", "slow_recovery", "build_fitness", "improving", "how_to_test"]
    title: str
    text: str
    reason: str  # why this recommendation is shown
    source: SourceRef | None
    link: Link | None


class FitnessAbout(BaseModel):
    model_is_placeholder: bool  # true: invented numbers, the UI must say so
    model_description: str
    trained_on: str
    target: str
    cv_mae: float
    cv_mae_sd: float
    cv_r2: float
    cv_mae_without_session: float  # the age, sex and BMI model, for comparison
    cv_r2_without_session: float
    interval_level: float
    interval_coverage: float | None
    n_tests: int | None
    n_people: int | None
    dataset_citation: str
    dataset_doi: str
    license_note: str
    disclaimer: str


class Fitness(BaseModel):
    # missing_profile: birth date, sex, height or weight missing (see missing_fields).
    # no_session: no saved recovery yet. ok: an estimate from the latest session.
    status: Literal["ok", "missing_profile", "no_session"]
    missing_fields: list[Literal["birth_date", "sex", "height_cm", "weight_kg"]]
    profile: FitnessProfile
    latest_session: RecoverySession | None
    estimate: VO2Estimate | None  # from the latest session and today's profile
    estimate_without_session: VO2Estimate | None  # age, sex and BMI only, for comparison
    percentiles: Percentiles
    trend: Trend
    recommendations: list[Recommendation]
    about: FitnessAbout
