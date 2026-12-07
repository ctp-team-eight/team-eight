"""Exercise real CSV parsing and transactions against a temporary demo database."""
import csv
import importlib.util
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('synthea', ROOT / 'database/imports/import_synthea.py')
synthea = importlib.util.module_from_spec(spec)
spec.loader.exec_module(synthea)


def write(folder, name, header, rows):
    with (folder / name).open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(header.split())
        writer.writerows(rows)


@pytest.fixture
def sample(tmp_path):
    db = tmp_path / 'demo.db'
    with sqlite3.connect(db) as conn:
        conn.executescript((ROOT / 'database/migrations/001_init.sql').read_text())
    write(tmp_path, 'patients.csv', 'Id FIRST LAST BIRTHDATE GENDER ZIP',
          [['p1', 'Synthetic', 'Patient', '1990-01-01', 'F', '00501']])
    write(tmp_path, 'encounters.csv', 'Id PATIENT START ENCOUNTERCLASS DESCRIPTION',
          [['e1', 'p1', '2020-01-01T12:00:00Z', 'wellness', 'Checkup']])
    observation_rows(tmp_path, [
        ['2020-01-01', 'p1', '4548-4', 'A1c', '6.2', '%', 'numeric'],
        ['2021-01-01', 'p1', '4548-4', 'A1c', '7.1', '%', 'numeric'],
        ['2021-01-01', 'p1', 'text', 'Result', 'negative', '', 'text'],
    ])
    return tmp_path, db


def observation_rows(folder, rows):
    write(folder, 'observations.csv', 'DATE PATIENT CODE DESCRIPTION VALUE UNITS TYPE', rows)


def test_import_and_repeat(sample):
    folder, db = sample
    counts = synthea.import_sqlite(folder, db)
    assert counts == dict(patients=1, encounters=1, observations=2, non_numeric=1, mixed_unit_rows=0)
    repeated = synthea.import_sqlite(folder, db)
    assert [repeated[t] for t in ('patients', 'encounters', 'observations')] == [0, 0, 0]
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT zip FROM patients').fetchone()[0] == '00501'
        assert conn.execute('SELECT provider_name FROM encounters').fetchone()[0] == 'Unknown provider'
        assert conn.execute('SELECT AVG(value) FROM observations').fetchone()[0] == pytest.approx(6.65)


@pytest.mark.parametrize('value,patient,error', [('nan', 'p1', ValueError), ('6', 'missing', sqlite3.IntegrityError)])
def test_bad_observation_rolls_back_whole_import(sample, value, patient, error):
    folder, db = sample
    observation_rows(folder, [['2020-01-01', patient, '4548-4', 'A1c', value, '%', 'numeric']])
    with pytest.raises(error):
        synthea.import_sqlite(folder, db)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM patients').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM encounters').fetchone()[0] == 0


def test_mixed_units_against_existing_history(sample):
    folder, db = sample
    synthea.import_sqlite(folder, db)
    observation_rows(folder, [['2022-01-01', 'p1', '4548-4', 'A1c', '45', 'mmol/mol', 'numeric']])
    counts = synthea.import_sqlite(folder, db)
    assert counts['mixed_unit_rows'] == 1 and counts['observations'] == 0
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM observations').fetchone()[0] == 2


def test_missing_database_is_not_created(tmp_path):
    db = tmp_path / 'missing.db'
    with pytest.raises(sqlite3.OperationalError):
        synthea.import_sqlite(tmp_path, db)
    assert not db.exists()
