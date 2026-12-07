"""Optional full-sample check: SYNTHEA_CSV_DIR=/path/to/csv PYTHONPATH=backend pytest this_file."""

import importlib.util
import os
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(not os.getenv("SYNTHEA_CSV_DIR"), reason="Set SYNTHEA_CSV_DIR to the unpacked official sample")
def test_full_sample_history_and_trends(tmp_path, monkeypatch):
    importer = load("synthea_import", "database/imports/import_synthea.py")
    seed = load("synthea_seed", "database/seeds/seed_demo.py")
    db = tmp_path / "sample.db"
    seed.build(db)
    with sqlite3.connect(db) as conn:
        original_users = conn.execute("SELECT * FROM users ORDER BY id").fetchall()
    folder = Path(os.environ["SYNTHEA_CSV_DIR"])
    counts = importer.import_sqlite(folder, db)
    assert all(counts[t] > 0 for t in ("patients", "encounters", "observations"))
    repeated = importer.import_sqlite(folder, db)
    assert all(repeated[t] == 0 for t in ("patients", "encounters", "observations"))
    imported_ids = {row[0] for row in importer.patients(folder)}
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("SELECT * FROM users ORDER BY id").fetchall() == original_users

    from app.core import config
    monkeypatch.setattr(config, "DATABASE_URL", None)
    monkeypatch.setattr(config, "DB_PATH", db)
    monkeypatch.setattr(config, "COOKIE_SECURE", False)
    app = load("app.synthea_integration_main", "backend/app/main.py").app
    with TestClient(app) as client:
        # Use the actual signup flow to claim an imported synthetic patient.
        for index in range(9):
            response = client.post("/api/v1/auth/register", json={
                "email": f"synthea{index}@medaid.test", "password": "sample-check-password",
            })
            assert response.status_code == 201, response.text
            with sqlite3.connect(db) as conn:
                patient = conn.execute("SELECT patient_id FROM users WHERE email = ?",
                                       (f"synthea{index}@medaid.test",)).fetchone()[0]
            if patient in imported_ids:
                break
        assert patient in imported_ids
        with sqlite3.connect(db) as conn:
            code = conn.execute("""SELECT code FROM observations WHERE patient_id = ?
                GROUP BY code HAVING COUNT(DISTINCT effective_date) >= 3
                ORDER BY COUNT(*) DESC LIMIT 1""", (patient,)).fetchone()[0]
            rows = conn.execute("""SELECT effective_date, value FROM observations
                WHERE patient_id = ? AND code = ? ORDER BY effective_date""", (patient, code)).fetchall()
            visit_count = conn.execute("SELECT COUNT(*) FROM encounters WHERE patient_id = ?", (patient,)).fetchone()[0]
        history = client.get("/api/v1/me/observations", params={"code": code, "limit": 100})
        assert history.status_code == 200, history.text
        assert history.json()["total"] == len(rows)
        received = []
        for offset in range(0, len(rows), 100):
            page = client.get("/api/v1/me/observations", params={"code": code, "limit": 100, "offset": offset})
            assert page.status_code == 200
            received.extend((r["effective_date"], r["value"]) for r in page.json()["items"])
        assert sorted(received) == sorted(rows)
        visits = client.get("/api/v1/me/encounters", params={"limit": 100})
        assert visits.status_code == 200, visits.text
        assert visits.json()["total"] == visit_count
        assert visits.json()["items"]
        trend = client.get("/api/v1/me/analytics/exposure", params={"code": code})
        assert trend.status_code == 200, trend.text
        assert trend.json()["status"] == "ok"
        # Independently integrate daily means, matching the engine's duplicate-date policy.
        daily = {}
        for day, value in rows:
            daily.setdefault(day, []).append(value)
        points = [(date.fromisoformat(day), sum(values) / len(values)) for day, values in sorted(daily.items())]
        area = sum((b[0] - a[0]).days * (a[1] + b[1]) / 2 for a, b in zip(points, points[1:]))
        expected = area / (points[-1][0] - points[0][0]).days
        assert trend.json()["time_weighted_average"] == pytest.approx(expected, abs=0.011)
        yearly = client.get("/api/v1/me/analytics/yearly", params={"code": code})
        assert yearly.status_code == 200 and yearly.json()["status"] == "ok"
        assert yearly.json()["years"]
