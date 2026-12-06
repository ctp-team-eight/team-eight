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


class LiveSummary(BaseModel):
    status: Literal["ok", "insufficient_data"]
    window_minutes: int
    n_points: int
    latest: LiveReading | None
    duration_minutes: float | None
    time_weighted_average: float | None  # from the C++ engine (trapezoid rule)
    simple_average: float | None  # plain mean of readings, to compare against
    readings: list[LiveReading]
