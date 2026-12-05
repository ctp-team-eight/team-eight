import sqlite3

from fastapi import APIRouter, Depends, Query

from ..core.db import get_db
from ..schemas.models import Page, Provider, Specialty
from ..services import providers

router = APIRouter(tags=["providers"])


@router.get("/providers", response_model=Page[Provider])
def search_providers(
    specialty: str | None = None,
    zip: str | None = Query(None, pattern=r"^\d{5}$"),
    radius_miles: float | None = Query(None, gt=0, le=100),
    accepts_medicare: bool = False,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: sqlite3.Connection = Depends(get_db),
):
    return providers.search(db, specialty, zip, radius_miles, accepts_medicare, limit, offset)


@router.get("/providers/{npi}", response_model=Provider)
def get_provider(npi: str, db: sqlite3.Connection = Depends(get_db)):
    return providers.get(db, npi)


@router.get("/specialties", response_model=list[Specialty])
def specialties(db: sqlite3.Connection = Depends(get_db)):
    return [dict(r) for r in db.execute("SELECT id, name FROM specialties ORDER BY name")]
