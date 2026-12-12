"""Builds a local demo database full of synthetic data.

    python database/seeds/seed_demo.py            # writes database/output/medaid.db
    python database/seeds/seed_demo.py --db PATH
    DATABASE_URL=postgresql://... python database/seeds/seed_demo.py

Everything here is generated. No real patients, and the provider records and
insurance statuses are simulated, so they are all labeled source="demo".

Demo logins (each linked to one synthetic patient):
    maria@medaid.test / demo1234
    james@medaid.test / demo1234
Other patients are left unclaimed, so Sign up can link a new account to one.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import secrets
import sqlite3
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
DEFAULT_DB = Path(os.getenv("MEDAID_DB", ROOT / "output" / "medaid.db"))
SEED_TABLES = (
    "patients", "users", "observations", "encounters", "specialties",
    "zip_codes", "providers", "provider_insurance", "fitness_profiles", "recovery_sessions",
)

rng = random.Random(8)  # fixed seed, so every teammate gets the same demo data


def new_id() -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


# Must match backend/app/core/security.py.
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


# ---------------------------------------------------------------- patients

PATIENTS = [
    # first, last, birth date, sex, zip, health profile
    ("Maria", "Lopez", "1968-04-12", "female", "10027", "diabetes_improving"),
    ("James", "Chen", "1975-09-30", "male", "11201", "hypertension"),
    ("Aisha", "Rahman", "1982-01-18", "female", "11372", "healthy"),
    ("David", "Okafor", "1959-07-04", "male", "10458", "cholesterol"),
    ("Sofia", "Petrova", "1990-11-22", "female", "11215", "healthy"),
    ("Kwame", "Mensah", "1964-03-09", "male", "10032", "diabetes_worsening"),
    ("Lena", "Novak", "1971-06-15", "female", "11354", "hypertension"),
    ("Omar", "Haddad", "1985-12-01", "male", "10001", "healthy"),
]

DEMO_ACCOUNTS = [("maria@medaid.test", 0), ("james@medaid.test", 1)]
DEMO_PASSWORD = "demo1234"

# LOINC code -> (display name, unit, decimals)
LABS = {
    "4548-4": ("Hemoglobin A1c", "%", 1),
    "2339-0": ("Glucose", "mg/dL", 0),
    "2093-3": ("Total cholesterol", "mg/dL", 0),
    "8480-6": ("Systolic blood pressure", "mm[Hg]", 0),
    "29463-7": ("Body weight", "kg", 1),
    "2085-9": ("HDL cholesterol", "mg/dL", 0),
}

# For each profile and lab: (start value, end value, noise). The series drifts
# linearly from start to end over the history, plus noise.
PROFILES = {
    "diabetes_improving": {
        "4548-4": (8.4, 6.3, 0.25), "2339-0": (178, 118, 12), "2093-3": (226, 194, 9),
        "8480-6": (138, 126, 6), "29463-7": (86, 77, 1.2),
    },
    "diabetes_worsening": {
        "4548-4": (6.2, 7.9, 0.2), "2339-0": (115, 165, 10), "2093-3": (205, 218, 8),
        "8480-6": (132, 141, 6), "29463-7": (92, 97, 1.0),
    },
    "hypertension": {
        "4548-4": (5.5, 5.8, 0.15), "2339-0": (96, 104, 7), "2093-3": (210, 198, 9),
        "8480-6": (152, 131, 7), "29463-7": (81, 79, 1.0),
    },
    "cholesterol": {
        "4548-4": (5.7, 5.9, 0.15), "2339-0": (101, 108, 7), "2093-3": (262, 201, 10),
        "8480-6": (134, 129, 6), "29463-7": (88, 85, 1.0),
    },
    "healthy": {
        "4548-4": (5.2, 5.3, 0.12), "2339-0": (88, 92, 6), "2093-3": (182, 188, 8),
        "8480-6": (116, 119, 5), "29463-7": (66, 67, 0.8),
    },
}

HISTORY_START = date(2019, 2, 1)
HISTORY_END = date(2026, 11, 20)


def reading_dates() -> list[date]:
    """Irregular visit dates: gaps of 1 to 14 months, like real lab history."""
    dates, d = [], HISTORY_START + timedelta(days=rng.randint(0, 60))
    while d <= HISTORY_END:
        dates.append(d)
        d += timedelta(days=rng.choice([30, 45, 90, 120, 180, 240, 300, 420]) + rng.randint(-10, 10))
    return dates


def observations_for(patient_id: str, profile: str) -> list[tuple]:
    rows = []
    span = (HISTORY_END - HISTORY_START).days
    for code, (start, end, noise) in PROFILES[profile].items():
        name, unit, decimals = LABS[code]
        dates = reading_dates()
        # Newly diagnosed diabetics are tested about monthly while their numbers are high.
        # This cluster is why a plain average over-states the long-term level.
        if profile.startswith("diabetes") and code in ("4548-4", "2339-0"):
            dates += [HISTORY_START + timedelta(days=d) for d in range(20, 330, 32)]
            dates = sorted(set(dates))
        # Occasionally a lab is repeated on the same day; the engine merges these.
        if len(dates) > 4:
            dates.append(dates[len(dates) // 2])
        for d in dates:
            frac = (d - HISTORY_START).days / span
            value = round(start + (end - start) * frac + rng.gauss(0, noise), decimals)
            rows.append((new_id(), patient_id, code, name, value, unit, d.isoformat()))
    # HDL has only two readings for everyone: shows the "not enough history" state.
    name, unit, _ = LABS["2085-9"]
    for d in (date(2024, 3, 11), date(2025, 9, 2)):
        rows.append((new_id(), patient_id, "2085-9", name, rng.randint(42, 61), unit, d.isoformat()))
    return rows


ENCOUNTER_TYPES = [
    ("wellness", "Annual physical exam"),
    ("ambulatory", "Follow-up for lab results"),
    ("ambulatory", "Medication review"),
    ("ambulatory", "Blood pressure check"),
    ("outpatient", "Eye exam"),
    ("emergency", "Ankle sprain"),
    ("ambulatory", "Flu-like symptoms"),
    ("outpatient", "Nutrition counseling"),
]

# ---------------------------------------------------------------- providers

SPECIALTIES = [
    ("family_medicine", "Family Medicine"),
    ("internal_medicine", "Internal Medicine"),
    ("cardiology", "Cardiology"),
    ("endocrinology", "Endocrinology"),
    ("pediatrics", "Pediatrics"),
    ("dermatology", "Dermatology"),
    ("obstetrics_gynecology", "Obstetrics & Gynecology"),
    ("orthopedic_surgery", "Orthopedic Surgery"),
]

ZIPS = {  # approximate centroids, New York City
    "10001": (40.7506, -73.9972, "New York"), "10027": (40.8116, -73.9465, "New York"),
    "10032": (40.8384, -73.9426, "New York"), "10453": (40.8521, -73.9123, "Bronx"),
    "10458": (40.8625, -73.8881, "Bronx"), "10461": (40.8477, -73.8400, "Bronx"),
    "11201": (40.6940, -73.9903, "Brooklyn"), "11215": (40.6626, -73.9860, "Brooklyn"),
    "11226": (40.6464, -73.9566, "Brooklyn"), "11354": (40.7684, -73.8272, "Flushing"),
    "11372": (40.7517, -73.8829, "Jackson Heights"), "10301": (40.6316, -74.0927, "Staten Island"),
}

FIRST = ["Elena", "Marcus", "Priya", "Daniel", "Grace", "Hassan", "Yuki", "Carlos", "Nadia",
         "Samuel", "Ines", "Victor", "Amara", "Leo", "Rosa", "Tomas", "Mei", "Ibrahim"]
LAST = ["Alvarez", "Brooks", "Desai", "Feldman", "Garcia", "Kim", "Moreau", "Nguyen", "Osei",
        "Patel", "Quinn", "Rossi", "Sato", "Tan", "Walsh", "Yilmaz", "Zhou", "Bennett"]
STREETS = ["Broadway", "Amsterdam Ave", "Atlantic Ave", "Grand Concourse", "Main St",
           "Flatbush Ave", "Northern Blvd", "Lenox Ave", "Court St", "Victory Blvd"]
PLANS = ["Aetna", "Blue Cross Blue Shield", "Cigna", "EmblemHealth", "Fidelis Care",
         "Healthfirst", "UnitedHealthcare"]


def make_providers(n: int = 36):
    providers, insurance, used = [], [], set()
    zips = list(ZIPS)
    for i in range(n):
        npi = f"19{rng.randint(10_000_000, 99_999_999)}"
        while npi in used:
            npi = f"19{rng.randint(10_000_000, 99_999_999)}"
        used.add(npi)
        spec = SPECIALTIES[i % len(SPECIALTIES)][0]
        z = rng.choice(zips)
        lat, lon, city = ZIPS[z]
        providers.append((
            npi, rng.choice(FIRST), rng.choice(LAST), rng.choice(["MD", "MD", "DO", "NP"]), spec,
            f"{rng.randint(10, 2400)} {rng.choice(STREETS)}", city, "NY", z,
            f"(212) 555-{rng.randint(1000, 9999)}",
            lat + rng.uniform(-0.008, 0.008), lon + rng.uniform(-0.008, 0.008),
        ))
        medicare = rng.choices(["accepts", "may_accept", None], weights=[6, 2, 1])[0]
        if medicare:
            insurance.append((npi, "Medicare", medicare, "demo"))
        for plan in rng.sample(PLANS, rng.randint(1, 4)):
            insurance.append((npi, plan, "in_network", "demo"))
    return providers, insurance


# ---------------------------------------------------------------- fitness demo

# A history of heart-rate recovery results for James, so the trend chart on the live page has
# something to show. SYNTHETIC, labeled source="demo": no real session produced these numbers.
# They use their own random generator, so the patients, labs and providers above stay exactly
# as before.
DEMO_FITNESS_PATIENT = 1  # James
DEMO_HEIGHT_CM = 178.0
DEMO_SESSIONS = 8  # one a week, the last on HISTORY_END


def demo_recovery_sessions(patient_id: str, birth_date: str, sex: str, weight_kg: float) -> list[tuple]:
    """Weekly squat tests over two months in which the recovery gets a little faster: the time
    constant tau falls from about 64 to 46 s, so the drop in the first minute rises. Each value
    follows the engine's curve, HRR60 = A * (1 - exp(-60 / tau)), plus noise."""
    import math

    sys.path.insert(0, str(ROOT.parent / "backend"))
    from app.services import fitness_model  # the same model the backend serves

    model = fitness_model.load_model(fitness_model.MODEL_PATH)
    version = "placeholder" if model.get("placeholder") else model["trained_on"]
    demo_rng = random.Random(2026)
    rows = []
    for k in range(DEMO_SESSIONS):
        day = HISTORY_END - timedelta(days=7 * (DEMO_SESSIONS - 1 - k))
        peak_at = datetime(day.year, day.month, day.day, 18, 30, demo_rng.randint(0, 59), tzinfo=timezone.utc)
        tau = 64 - 18 * k / (DEMO_SESSIONS - 1) + demo_rng.gauss(0, 2.5)
        rest = 78 + demo_rng.gauss(0, 2)
        amplitude = 42 + demo_rng.gauss(0, 2.5)
        hrr60 = amplitude * (1 - math.exp(-60 / tau)) + demo_rng.gauss(0, 1.2)
        values = {"age": (day - date.fromisoformat(birth_date)).days / 365.25,
                  "sex_female": 1.0 if sex == "female" else 0.0,
                  "bmi": weight_kg / (DEMO_HEIGHT_CM / 100) ** 2, "hrr60": hrr60, "tau": tau}
        e = fitness_model.estimate(model, "with_recovery", values, sex)
        rows.append((
            str(uuid.UUID(int=demo_rng.getrandbits(128), version=4)), patient_id,
            peak_at.strftime("%Y-%m-%dT%H:%M:%S.000Z"), peak_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "demo",
            round(rest + amplitude, 1), round(hrr60, 1), "measured", round(tau, 1),
            round(abs(demo_rng.gauss(4, 1)) + 1, 1), round(rest, 1), round(demo_rng.uniform(0.95, 0.99), 3),
            demo_rng.randint(150, 180), "ok", e["estimate"], e["low"], e["high"], version,
        ))
    return rows


# ---------------------------------------------------------------- build


def build(db_path: Path) -> None:
    rng.seed(8)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys = ON")
    for migration in sorted(MIGRATIONS.glob("*.sql")):  # 001_init.sql, 002_..., in order
        con.executescript(migration.read_text())

    patient_ids = []
    obs_count = enc_count = 0
    for first, last, birth, sex, z, profile in PATIENTS:
        pid = new_id()
        patient_ids.append(pid)
        con.execute("INSERT INTO patients VALUES (?,?,?,?,?,?)", (pid, first, last, birth, sex, z))
        obs = observations_for(pid, profile)
        con.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?)", obs)
        obs_count += len(obs)
        d = HISTORY_START + timedelta(days=rng.randint(0, 90))
        while d <= HISTORY_END:
            etype, reason = rng.choice(ENCOUNTER_TYPES)
            doctor = f"Dr. {rng.choice(FIRST)} {rng.choice(LAST)}"
            con.execute("INSERT INTO encounters VALUES (?,?,?,?,?,?)",
                        (new_id(), pid, d.isoformat(), etype, reason, doctor))
            enc_count += 1
            d += timedelta(days=rng.randint(60, 300))

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for email, idx in DEMO_ACCOUNTS:
        con.execute("INSERT INTO users VALUES (?,?,?,?,?)",
                    (new_id(), email, hash_password(DEMO_PASSWORD), patient_ids[idx], now))

    con.executemany("INSERT INTO specialties VALUES (?,?)", SPECIALTIES)
    con.executemany("INSERT INTO zip_codes VALUES (?,?,?)",
                    [(z, lat, lon) for z, (lat, lon, _) in ZIPS.items()])
    providers, insurance = make_providers()
    con.executemany("INSERT INTO providers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", providers)
    con.executemany("INSERT INTO provider_insurance VALUES (?,?,?,?)", insurance)

    # James's height, weight (his latest body-weight lab) and synthetic recovery history.
    first, last, birth, sex, *_ = PATIENTS[DEMO_FITNESS_PATIENT]
    james = patient_ids[DEMO_FITNESS_PATIENT]
    weight = con.execute("""SELECT value FROM observations WHERE patient_id = ? AND code = '29463-7'
                            ORDER BY effective_date DESC LIMIT 1""", (james,)).fetchone()[0]
    con.execute("INSERT INTO fitness_profiles VALUES (?,?,?,?,?,?)",
                (james, None, None, DEMO_HEIGHT_CM, weight, now))
    sessions = demo_recovery_sessions(james, birth, sex, weight)
    con.executemany(f"INSERT INTO recovery_sessions VALUES ({','.join('?' * 18)})", sessions)
    con.commit()
    con.close()

    print(f"Wrote {db_path}")
    print(f"  {len(PATIENTS)} patients, {obs_count} observations, {enc_count} encounters, "
          f"{len(providers)} providers")
    print(f"  Demo logins: {', '.join(e for e, _ in DEMO_ACCOUNTS)} (password: {DEMO_PASSWORD})")
    print(f"  {len(sessions)} demo recovery sessions for {first} {last} (synthetic, source \"demo\")")


def seed_postgres(database_url: str) -> bool:
    """Apply the demo schema and load the seed only into an empty PostgreSQL database."""
    import psycopg
    from psycopg import sql

    with psycopg.connect(database_url, client_encoding="UTF8") as target:
        target.execute("SELECT pg_advisory_xact_lock(683810420)")
        for folder in (MIGRATIONS, MIGRATIONS / "postgresql"):
            for migration in sorted(folder.glob("*.sql")):
                target.execute(migration.read_text())
        if target.execute("SELECT 1 FROM patients LIMIT 1").fetchone():
            return False

        with TemporaryDirectory() as temp:
            path = Path(temp) / "medaid.db"
            build(path)
            with sqlite3.connect(path) as source, target.cursor() as cursor:
                for table in SEED_TABLES:
                    rows = source.execute(f"SELECT * FROM {table}")
                    columns = sql.SQL(", ").join(sql.Identifier(col[0]) for col in rows.description)
                    copy_sql = sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(table), columns)
                    with cursor.copy(copy_sql) as copy:
                        for row in rows:
                            copy.write_row(row)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, help="Build a SQLite database at this path.")
    args = parser.parse_args()
    database_url = os.getenv("DATABASE_URL")
    if args.db is not None or not database_url:
        build(args.db or DEFAULT_DB)
    elif seed_postgres(database_url):
        print("Initialized PostgreSQL with the synthetic demo seed.")
    else:
        print("PostgreSQL schema is ready. Existing data was retained.")
