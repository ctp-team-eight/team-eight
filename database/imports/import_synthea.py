"""Load a Synthea CSV export into an initialized MedAid database."""

import argparse
import csv
import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import psycopg
from psycopg import sql


def read_csv(folder, file, required):
    with (folder / file).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        missing = set(required.split()) - set(rows.fieldnames or [])
        if missing:
            raise ValueError(f"{file}: missing columns {sorted(missing)}")
        for row in rows:
            if None in row or None in row.values():
                raise ValueError(f"{file}:{rows.line_num}: incorrect number of CSV fields")
            yield {k: v.strip() for k, v in row.items()}


def key(kind, *parts):
    if not parts[0]:
        raise ValueError(f"Missing {kind} identifier")
    return str(uuid5(NAMESPACE_URL, json.dumps(["MedAid/Synthea", kind, *parts])))


def day(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()


def patients(folder):
    for r in read_csv(folder, "patients.csv", "Id FIRST LAST BIRTHDATE GENDER ZIP"):
        yield (key("patient", r["Id"]), r["FIRST"], r["LAST"], day(r["BIRTHDATE"]),
               {"M": "male", "F": "female"}.get(r["GENDER"], r["GENDER"]), r["ZIP"])


def encounters(folder):
    names = {}
    if (folder / "providers.csv").exists():
        names = {r["Id"]: r["NAME"] for r in read_csv(folder, "providers.csv", "Id NAME")}
    for r in read_csv(folder, "encounters.csv", "Id PATIENT START ENCOUNTERCLASS DESCRIPTION"):
        yield (key("encounter", r["Id"]), key("patient", r["PATIENT"]), day(r["START"]),
               r["ENCOUNTERCLASS"], r.get("REASONDESCRIPTION") or r["DESCRIPTION"],
               names.get(r.get("PROVIDER")) or "Unknown provider")


def observations(folder, counts):
    for r in read_csv(folder, "observations.csv", "DATE PATIENT CODE DESCRIPTION VALUE UNITS TYPE"):
        if r["TYPE"].lower() != "numeric":
            counts["non_numeric"] += 1
            continue
        value = float(r["VALUE"])
        if not math.isfinite(value) or not r["CODE"]:
            raise ValueError("Numeric observations need a finite value and a code")
        oid = key("observation", r["PATIENT"], r.get("ENCOUNTER", ""), r["DATE"],
                  r["CODE"], str(value), r["UNITS"])
        yield (oid, key("patient", r["PATIENT"]), r["CODE"], r["DESCRIPTION"], value,
               r["UNITS"], day(r["DATE"]))


def load_table(cur, table, columns, rows, counts):
    target = sql.Identifier(table)
    cols = sql.SQL(", ").join(map(sql.Identifier, columns.split()))
    cur.execute(sql.SQL("CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA")
                .format(cols, target))
    with cur.copy("COPY incoming FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)
    if table == "observations":
        # Analytics groups by patient and code. Exclude an incoming series if its
        # units disagree, including with data previously loaded for that patient.
        cur.execute("""
            DELETE FROM incoming i USING (
                SELECT patient_id, code FROM (
                    SELECT patient_id, code, unit FROM incoming
                    UNION ALL
                    SELECT o.patient_id, o.code, o.unit FROM observations o
                    JOIN (SELECT DISTINCT patient_id, code FROM incoming) s USING (patient_id, code)
                ) units GROUP BY patient_id, code HAVING COUNT(DISTINCT unit) > 1
            ) mixed WHERE i.patient_id = mixed.patient_id AND i.code = mixed.code
        """)
        counts["mixed_unit_rows"] = cur.rowcount
    cur.execute(sql.SQL("INSERT INTO {} ({}) SELECT {} FROM incoming ON CONFLICT (id) DO NOTHING")
                .format(target, cols, cols))
    counts[table] = cur.rowcount
    cur.execute("DROP TABLE incoming")


def import_csv(folder, url):
    counts = {"non_numeric": 0}
    with psycopg.connect(url) as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(704118206)")
        load_table(cur, "patients", "id first_name last_name birth_date sex zip", patients(folder), counts)
        load_table(cur, "encounters", "id patient_id encounter_date encounter_type reason provider_name",
                   encounters(folder), counts)
        load_table(cur, "observations", "id patient_id code display_name value unit effective_date",
                   observations(folder, counts), counts)
    return counts


def import_sqlite(folder, db_path):
    """Use the same validation and stable IDs as the PostgreSQL importer."""
    counts = {"non_numeric": 0}
    # Refuse to create a blank database when a path is mistyped.
    uri = Path(db_path).resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True)) as conn, conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")
        tables = [
            ("patients", "id first_name last_name birth_date sex zip", patients(folder)),
            ("encounters", "id patient_id encounter_date encounter_type reason provider_name", encounters(folder)),
            ("observations", "id patient_id code display_name value unit effective_date", observations(folder, counts)),
        ]
        for table, columns, rows in tables:
            # Table and column names come exclusively from the constants above.
            conn.execute(f"CREATE TEMP TABLE incoming AS SELECT {','.join(columns.split())} FROM {table} WHERE 0")
            placeholders = ",".join("?" for _ in columns.split())
            conn.executemany(f"INSERT INTO incoming VALUES ({placeholders})", rows)
            if table == "observations":
                conn.execute("""DELETE FROM incoming WHERE (patient_id, code) IN (
                    SELECT patient_id, code FROM (
                        SELECT patient_id, code, unit FROM incoming
                        UNION ALL
                        SELECT o.patient_id, o.code, o.unit FROM observations o
                        JOIN (SELECT DISTINCT patient_id, code FROM incoming) s USING (patient_id, code)
                    ) GROUP BY patient_id, code HAVING COUNT(DISTINCT unit) > 1
                )""")
                counts["mixed_unit_rows"] = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute(f"INSERT INTO {table} ({','.join(columns.split())}) SELECT * FROM incoming WHERE 1 ON CONFLICT (id) DO NOTHING")
            counts[table] = conn.execute("SELECT changes()").fetchone()[0]
            conn.execute("DROP TABLE incoming")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_directory", type=Path)
    parser.add_argument("--db", type=Path, help="Import into this existing SQLite database instead of DATABASE_URL")
    args = parser.parse_args()
    if args.db:
        result = import_sqlite(args.csv_directory, args.db)
    elif os.getenv("DATABASE_URL"):
        result = import_csv(args.csv_directory, os.environ["DATABASE_URL"])
    else:
        parser.error("Set DATABASE_URL or provide --db for an initialized SQLite database.")
    print(json.dumps(result, indent=2))
