"""Everything under /me. The patient always comes from the session (current_patient),
never from the URL or the request body."""

import json
from datetime import date

from fastapi import APIRouter, Depends, Query, Response

from ..core import config
from ..core.db import Database, get_db
from ..core.deps import CurrentPatient, current_patient
from ..schemas.models import (
    AccessLogEntry, Encounter, Exposure, Observation, ObservationType, Page, Profile, ProfileUpdate,
    YearlyAverages,
)
from ..services import access_log, analytics, fitness

router = APIRouter(prefix="/me", tags=["me"])


def load_profile(db: Database, patient_id: str, email: str) -> dict:
    row = db.execute(
        "SELECT first_name, last_name, zip FROM patients WHERE id = ?",
        (patient_id,),
    ).fetchone()
    # Birth date and sex as the patient entered them if they did, else from the record; height
    # and weight for the fitness estimate.
    body = fitness.profile(db, patient_id)
    return {"email": email, **dict(row), **body}


@router.get("", response_model=Profile)
def get_me(me: CurrentPatient = Depends(current_patient), db: Database = Depends(get_db)):
    access_log.record(db, me.patient_id, "profile")
    return load_profile(db, me.patient_id, me.email)


@router.patch("", response_model=Profile)
def update_me(body: ProfileUpdate, me: CurrentPatient = Depends(current_patient),
              db: Database = Depends(get_db)):
    changes = body.model_dump(exclude_unset=True)
    if "birth_date" in changes and changes["birth_date"] is not None:
        changes["birth_date"] = changes["birth_date"].isoformat()
    if changes:
        fitness.update_profile(db, me.patient_id, changes)
    access_log.record(db, me.patient_id, "profile (updated)")
    return load_profile(db, me.patient_id, me.email)


@router.delete("", status_code=204)
def delete_me(me: CurrentPatient = Depends(current_patient), db: Database = Depends(get_db)):
    # Removes the login, its history, live readings, recovery results and anything the patient
    # entered. The synthetic records stay, unclaimed, exactly as they were seeded.
    for table in ("access_log", "live_readings", "recovery_sessions", "fitness_profiles"):
        db.execute(f"DELETE FROM {table} WHERE patient_id = ?", (me.patient_id,))
    db.execute("DELETE FROM users WHERE id = ?", (me.user_id,))
    resp = Response(status_code=204)
    resp.delete_cookie(config.SESSION_COOKIE, path="/")
    return resp


@router.get("/observation-types", response_model=list[ObservationType])
def observation_types(me: CurrentPatient = Depends(current_patient),
                      db: Database = Depends(get_db)):
    rows = db.execute(
        """SELECT o.code, o.display_name, o.unit, COUNT(*) AS n_readings,
                  (SELECT value FROM observations l WHERE l.patient_id = o.patient_id
                     AND l.code = o.code ORDER BY effective_date DESC LIMIT 1) AS latest_value,
                  MAX(o.effective_date) AS latest_date
           FROM observations o WHERE o.patient_id = ?
           GROUP BY o.patient_id, o.code, o.display_name, o.unit ORDER BY o.display_name""",
        (me.patient_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/observations", response_model=Page[Observation])
def observations(
    code: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    me: CurrentPatient = Depends(current_patient),
    db: Database = Depends(get_db),
):
    where, args = "patient_id = ?", [me.patient_id]
    if code:
        where += " AND code = ?"
        args.append(code)
    if from_date:
        where += " AND effective_date >= ?"
        args.append(from_date.isoformat())
    if to_date:
        where += " AND effective_date <= ?"
        args.append(to_date.isoformat())
    total = db.execute(
        f"SELECT COUNT(*) AS total FROM observations WHERE {where}", args,
    ).fetchone()["total"]
    rows = db.execute(
        f"""SELECT code, display_name, value, unit, effective_date FROM observations
            WHERE {where} ORDER BY effective_date LIMIT ? OFFSET ?""",
        [*args, limit, offset],
    ).fetchall()
    access_log.record(db, me.patient_id, f"observations{f' ({code})' if code else ''}")
    return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/encounters", response_model=Page[Encounter])
def encounters(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    me: CurrentPatient = Depends(current_patient),
    db: Database = Depends(get_db),
):
    total = db.execute("SELECT COUNT(*) AS total FROM encounters WHERE patient_id = ?",
                       (me.patient_id,)).fetchone()["total"]
    rows = db.execute(
        """SELECT encounter_date, encounter_type, reason, provider_name FROM encounters
           WHERE patient_id = ? ORDER BY encounter_date DESC LIMIT ? OFFSET ?""",
        (me.patient_id, limit, offset),
    ).fetchall()
    access_log.record(db, me.patient_id, "encounters")
    return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/analytics/exposure", response_model=Exposure)
def exposure(code: str, me: CurrentPatient = Depends(current_patient),
             db: Database = Depends(get_db)):
    result = analytics.exposure(db, me.patient_id, code)
    access_log.record(db, me.patient_id, f"analytics ({code})")
    return result


@router.get("/analytics/yearly", response_model=YearlyAverages)
def yearly(code: str, me: CurrentPatient = Depends(current_patient),
           db: Database = Depends(get_db)):
    result = analytics.yearly_averages(db, me.patient_id, code)
    access_log.record(db, me.patient_id, f"yearly averages ({code})")
    return result


@router.get("/access-log", response_model=Page[AccessLogEntry])
def get_access_log(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    me: CurrentPatient = Depends(current_patient),
    db: Database = Depends(get_db),
):
    total = db.execute("SELECT COUNT(*) AS total FROM access_log WHERE patient_id = ?",
                       (me.patient_id,)).fetchone()["total"]
    tie_breaker = "insert_order" if db.is_postgres else "rowid"
    rows = db.execute(
        f"""SELECT accessed_at, actor, resource FROM access_log WHERE patient_id = ?
            ORDER BY accessed_at DESC, {tie_breaker} DESC LIMIT ? OFFSET ?""",
        (me.patient_id, limit, offset),
    ).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/export")
def export(me: CurrentPatient = Depends(current_patient), db: Database = Depends(get_db)):
    data = {
        "profile": load_profile(db, me.patient_id, me.email),
        "observations": [dict(r) for r in db.execute(
            """SELECT code, display_name, value, unit, effective_date FROM observations
               WHERE patient_id = ? ORDER BY code, effective_date""", (me.patient_id,))],
        "encounters": [dict(r) for r in db.execute(
            """SELECT encounter_date, encounter_type, reason, provider_name FROM encounters
               WHERE patient_id = ? ORDER BY encounter_date""", (me.patient_id,))],
        "live_readings": [dict(r) for r in db.execute(
            """SELECT recorded_at, bpm, source FROM live_readings
               WHERE patient_id = ? ORDER BY recorded_at""", (me.patient_id,))],
        "recovery_sessions": [fitness.session_out(r) for r in fitness.all_sessions(db, me.patient_id)],
        "note": ("Synthetic data generated for the MedAid demo. Recovery sessions with source "
                 "\"demo\" are synthetic too; fitness estimates are educational, not a diagnosis."),
    }
    access_log.record(db, me.patient_id, "export")
    return Response(
        json.dumps(data, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="medaid-export.json"'},
    )
