"""The fitness estimate and the recovery history, under /me like all patient data: the patient
comes from the session cookie, never from the URL. See docs/fitness-api.md."""

from fastapi import APIRouter, Depends, Query

from ..core.db import Database, get_db
from ..core.deps import CurrentPatient, current_patient
from ..schemas.models import Fitness, Page, RecoverySession
from ..services import access_log, fitness

router = APIRouter(prefix="/me", tags=["fitness"])


@router.get("/fitness", response_model=Fitness)
def get_fitness(me: CurrentPatient = Depends(current_patient), db: Database = Depends(get_db)):
    result = fitness.fitness(db, me.patient_id)
    # The live page may ask again after each new result: one log line a minute is enough.
    access_log.record(db, me.patient_id, "fitness estimate", dedupe_seconds=60)
    return result


@router.get("/recovery-sessions", response_model=Page[RecoverySession])
def recovery_sessions(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                      me: CurrentPatient = Depends(current_patient), db: Database = Depends(get_db)):
    result = fitness.sessions_page(db, me.patient_id, limit, offset)
    access_log.record(db, me.patient_id, "recovery sessions", dedupe_seconds=60)
    return result
