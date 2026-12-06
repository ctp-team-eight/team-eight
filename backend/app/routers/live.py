"""Live readings from a wearable, under /me/live. Like the rest of /me, the patient comes
from the session cookie, never from the URL or the request body."""

import sqlite3

from fastapi import APIRouter, Depends, Query, Response

from ..core.db import get_db
from ..core.deps import CurrentPatient, current_patient
from ..schemas.models import LiveReading, LiveReadingIn, LiveSummary
from ..services import access_log, live

router = APIRouter(prefix="/me/live", tags=["live"])


@router.post("/readings", status_code=201, response_model=LiveReading)
def add_reading(body: LiveReadingIn, me: CurrentPatient = Depends(current_patient),
                db: sqlite3.Connection = Depends(get_db)):
    return live.add(db, me.patient_id, body.bpm, body.source)


@router.get("", response_model=LiveSummary)
def get_live(minutes: int = Query(10, ge=1, le=60),
             me: CurrentPatient = Depends(current_patient),
             db: sqlite3.Connection = Depends(get_db)):
    result = live.summary(db, me.patient_id, minutes)
    # The page asks every 2 seconds: one log line a minute is enough to show it was read.
    access_log.record(db, me.patient_id, "live heart rate", dedupe_seconds=60)
    return result


@router.delete("/readings", status_code=204)
def clear_readings(me: CurrentPatient = Depends(current_patient),
                   db: sqlite3.Connection = Depends(get_db)):
    live.clear(db, me.patient_id)
    return Response(status_code=204)
