"""Provider search, including the distance-from-zip filter."""

import math

from ..core.db import Database, Row
from ..core.errors import ApiError

EARTH_RADIUS_MILES = 3958.8


def miles_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def _to_provider(db: Database, row: Row, distance: float | None) -> dict:
    insurance = db.execute(
        "SELECT name, status, source FROM provider_insurance WHERE npi = ? ORDER BY name != 'Medicare', name",
        (row["npi"],),
    ).fetchall()
    return {
        "npi": row["npi"],
        "name": f"{row['first_name']} {row['last_name']}",
        "credential": row["credential"],
        "specialty": {"id": row["specialty_id"], "name": row["specialty_name"]},
        "address": row["address"], "city": row["city"], "state": row["state"],
        "zip": row["zip"], "phone": row["phone"],
        "distance_miles": None if distance is None else round(distance, 1),
        "insurance": [dict(i) for i in insurance],
    }


_SELECT = """SELECT p.*, s.name AS specialty_name FROM providers p
             JOIN specialties s ON s.id = p.specialty_id"""


def search(db: Database, specialty, zip_code, radius_miles, accepts_medicare, limit, offset) -> dict:
    sql, args = _SELECT + " WHERE 1=1", []
    if specialty:
        sql += " AND p.specialty_id = ?"
        args.append(specialty)
    if accepts_medicare:
        sql += """ AND EXISTS (SELECT 1 FROM provider_insurance i WHERE i.npi = p.npi
                   AND i.name = 'Medicare' AND i.status IN ('accepts', 'may_accept'))"""
    rows = db.execute(sql + " ORDER BY p.last_name, p.first_name", args).fetchall()

    results: list[tuple[Row, float | None]] = [(r, None) for r in rows]
    if zip_code:
        origin = db.execute("SELECT latitude, longitude FROM zip_codes WHERE zip = ?",
                            (zip_code,)).fetchone()
        if origin is None:
            raise ApiError(422, "validation_failed", "Some fields are invalid.",
                           [{"field": "zip", "message": "We don't have this zip code yet."}])
        radius = radius_miles or 10
        latitude, longitude = origin["latitude"], origin["longitude"]
        results = sorted(
            ((r, miles_between(latitude, longitude, r["latitude"], r["longitude"])) for r in rows),
            key=lambda pair: pair[1],
        )
        results = [(r, d) for r, d in results if d <= radius]

    page = results[offset: offset + limit]
    return {
        "items": [_to_provider(db, r, d) for r, d in page],
        "total": len(results), "limit": limit, "offset": offset,
    }


def get(db: Database, npi: str) -> dict:
    row = db.execute(_SELECT + " WHERE p.npi = ?", (npi,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Provider not found.")
    return _to_provider(db, row, None)
