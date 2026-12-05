"""Shared dependencies. current_patient is the ONE place that decides whose data a
request may read (rule 2 in docs/api-conventions.md, "Patient data access")."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Cookie, Depends

from . import config
from .db import get_db
from .errors import ApiError
from .security import hash_token


@dataclass(frozen=True)
class CurrentPatient:
    user_id: str
    patient_id: str
    email: str


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def current_patient(
    db: sqlite3.Connection = Depends(get_db),
    session: str | None = Cookie(default=None, alias=config.SESSION_COOKIE),
) -> CurrentPatient:
    if not session:
        raise ApiError(401, "not_authenticated", "Please log in.")
    row = db.execute(
        """SELECT u.id, u.patient_id, u.email, s.expires_at
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = ?""",
        (hash_token(session),),
    ).fetchone()
    if row is None or row["expires_at"] < utc_now():
        raise ApiError(401, "not_authenticated", "Your session has ended. Please log in again.")
    return CurrentPatient(user_id=row["id"], patient_id=row["patient_id"], email=row["email"])
