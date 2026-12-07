"""Synthetic fixtures only; exercise the shared SQL on SQLite or PostgreSQL."""

import csv
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
spec = importlib.util.spec_from_file_location("import_cms", ROOT / "database/imports/import_cms.py")
cms = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cms)


@pytest.fixture
def sample(tmp_path):
    headers = ["NPI", "Provider First Name", "Provider Last Name", "pri_spec", "Cred",
               "adr_ln_1", "adr_ln_2", "City/Town", "State", "ZIP Code",
               "Telephone Number", "ind_assgn"]
    rows = [
        ["1234567890", "Test", "Clinician", "CARDIOLOGY", "MD", "1 Test St", "", "New York", "NY", "10001-1234", "", "Y"],
        ["1234567890", "Test", "Clinician", "CARDIOLOGY", "MD", "2 Test St", "", "New York", "NY", "10001", "", "M"],
        ["1234567891", "Sample", "Doctor", "FAMILY PRACTICE", "DO", "3 Test St", "", "New York", "NY", "10001", "", "M"],
        ["1234567892", "Other", "State", "CARDIOLOGY", "MD", "4 Test St", "", "Boston", "MA", "02101", "", "Y"],
        ["1234567893", "Missing", "Location", "CARDIOLOGY", "MD", "5 Test St", "", "New York", "NY", "99999", "", "Y"],
    ]
    csv_path = tmp_path / "cms.csv"
    def write(data=rows, names=headers):
        with csv_path.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(names)
            writer.writerows(data)
    write()
    zcta = tmp_path / "zcta.txt"
    zcta.write_text("GEOID|INTPTLAT|INTPTLONG  \n10001|40.75|-73.99\n")
    return csv_path, zcta, write, rows, headers


@pytest.fixture
def database(tmp_path):
    url = os.getenv("MEDAID_TEST_DATABASE_URL")
    schema = "cms_test_" + uuid4().hex
    if url:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        url = make_conninfo(url, options=f"-c search_path={schema}")
        conn = psycopg.connect(url)
        options = {"url": url}
    else:
        path = tmp_path / "demo.db"
        conn = sqlite3.connect(path)
        options = {"db_path": path}
    try:
        schema_sql = (ROOT / "database/migrations/001_init.sql").read_text()
        if url:
            conn.execute(schema_sql)
        else:
            conn.executescript(schema_sql)
        conn.commit()
        yield options, conn
    finally:
        conn.close()
        if url:
            with psycopg.connect(os.environ["MEDAID_TEST_DATABASE_URL"], autocommit=True) as admin:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_import_repeat_and_search(sample, database):
    csv_path, zcta, _, _, _ = sample
    options, conn = database
    counts = cms.import_cms(csv_path, zcta, **options)
    assert counts == dict(providers=2, duplicate_npi=1, outside_state=1,
                          missing_centroid=1, invalid_provider=0)
    cms.import_cms(csv_path, zcta, **options)
    assert conn.execute("SELECT COUNT(*) FROM providers").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM provider_insurance").fetchone()[0] == 2
    assert conn.execute("SELECT address FROM providers WHERE npi='1234567890'").fetchone()[0] == "1 Test St"
    # The existing backend search must recognize both Medicare assignment statuses.
    from app.core.db import Database
    from app.services.providers import get, search
    if options.get("url"):
        conn.row_factory = psycopg.rows.dict_row
    else:
        conn.row_factory = sqlite3.Row
    page = search(Database(conn), None, "10001", 5, True, 20, 0)
    assert page["total"] == 2
    assert all(p["distance_miles"] == 0 for p in page["items"])
    assert all(p["insurance"][0]["source"] == "cms" for p in page["items"])
    profile = get(Database(conn), "1234567890")
    assert profile["specialty"]["name"] == "Cardiology"
    assert profile["insurance"] == [{"name": "Medicare", "status": "accepts", "source": "cms"}]


def test_old_headers_and_unknown_assignment(sample, database):
    csv_path, zcta, write, rows, headers = sample
    options, conn = database
    cms.import_cms(csv_path, zcta, **options)
    rows[0][-1] = ""
    write(rows, ["Pri_spec" if h == "pri_spec" else cms.ALIASES.get(h, h) for h in headers])
    cms.import_cms(csv_path, zcta, **options)
    assert conn.execute("SELECT COUNT(*) FROM provider_insurance WHERE npi='1234567890'").fetchone()[0] == 0


def test_malformed_csv_rolls_back(sample, database):
    csv_path, zcta, write, rows, _ = sample
    options, conn = database
    write([rows[0], ["bad", "short row"]])
    with pytest.raises(ValueError, match="field count"):
        cms.import_cms(csv_path, zcta, **options)
    assert conn.execute("SELECT COUNT(*) FROM providers").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM zip_codes").fetchone()[0] == 0


def test_centroid_formats_and_invalid_coordinates(sample):
    _, zcta, _, _, _ = sample
    zcta.write_text("GEOID\tINTPTLAT\tINTPTLONG  \n00501\t40.8\t-73.0\n")
    assert cms.centroids(zcta) == {"00501": (40.8, -73.0)}
    zcta.write_text("GEOID|INTPTLAT|INTPTLONG\n10001|nan|-73.0\n")
    with pytest.raises(ValueError, match="coordinates"):
        cms.centroids(zcta)


def test_missing_required_column_rolls_back(sample, database):
    csv_path, zcta, write, _, headers = sample
    options, conn = database
    write([], headers[:-1])
    with pytest.raises(ValueError, match="missing columns: ind_assgn"):
        cms.import_cms(csv_path, zcta, **options)
    assert conn.execute("SELECT COUNT(*) FROM zip_codes").fetchone()[0] == 0
