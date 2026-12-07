"""Import CMS clinicians and Census ZCTA coordinates into an initialized demo database."""

import argparse
import csv
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import psycopg


# CMS renamed these columns; accept current and older national files.
ALIASES = {
    "Provider First Name": "frst_nm", "Provider Last Name": "lst_nm",
    "City/Town": "cty", "State": "st", "ZIP Code": "zip",
    "Telephone Number": "phn_numbr",
}


def read_rows(path, required, *, delimiter=",", aliases=None):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"{path}: missing header")
        aliases = {name.casefold(): alias for name, alias in (aliases or {}).items()}
        headers = [name.strip().casefold() for name in reader.fieldnames]
        reader.fieldnames = [aliases.get(name, name) for name in headers]
        if len(set(reader.fieldnames)) != len(headers):
            raise ValueError(f"{path}: duplicate column names")
        missing = required.difference(reader.fieldnames)
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}:{reader.line_num}: incorrect field count")
            yield {name: value.strip() for name, value in row.items()}


def centroids(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        header = stream.readline()
    delimiter = "|" if "|" in header else "\t"
    result = {}
    for row in read_rows(path, {"geoid", "intptlat", "intptlong"}, delimiter=delimiter):
        zip_code = row["geoid"]
        lat, lon = float(row["intptlat"]), float(row["intptlong"])
        if not re.fullmatch(r"[0-9]{5}", zip_code):
            raise ValueError(f"Invalid ZCTA: {zip_code}")
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"Invalid coordinates for {zip_code}")
        if zip_code in result:
            raise ValueError(f"Duplicate ZCTA: {zip_code}")
        result[zip_code] = (lat, lon)
    if not result:
        raise ValueError(f"{path}: no ZCTA records")
    return result


def import_cms(cms_path, zcta_path, *, url=None, db_path=None, state="NY"):
    """Keep the first usable row per NPI in file order; refresh it on reruns."""
    if bool(url) == bool(db_path):
        raise ValueError("Choose exactly one PostgreSQL URL or SQLite database path")
    points = centroids(zcta_path)
    counts = dict(providers=0, duplicate_npi=0, outside_state=0, missing_centroid=0,
                  invalid_provider=0)
    seen = set()
    if url:
        connection = psycopg.connect(url)
    else:
        # mode=rw prevents accidentally creating an empty SQLite database.
        connection = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=rw", uri=True)
        connection.execute("PRAGMA foreign_keys = ON")
    with closing(connection) as conn, conn:
        def execute(query, args=()):
            return conn.execute(query.replace("?", "%s") if url else query, args)

        if url:
            execute("SELECT pg_advisory_xact_lock(704118207)")
        else:
            execute("BEGIN IMMEDIATE")
        for zip_code, (lat, lon) in points.items():
            execute("""INSERT INTO zip_codes (zip, latitude, longitude) VALUES (?, ?, ?)
                ON CONFLICT (zip) DO UPDATE SET latitude=excluded.latitude, longitude=excluded.longitude""",
                    (zip_code, lat, lon))
        required = {"npi", "frst_nm", "lst_nm", "pri_spec", "adr_ln_1", "cty",
                    "st", "zip", "ind_assgn"}
        specialties = {
            name.casefold(): specialty
            for specialty, name in execute("SELECT id, name FROM specialties ORDER BY id DESC")
        }
        for row in read_rows(cms_path, required, aliases=ALIASES):
            if row["st"].upper() != state.upper():
                counts["outside_state"] += 1
                continue
            npi = row["npi"]
            if not (re.fullmatch(r"[0-9]{10}", npi) and row["frst_nm"] and row["lst_nm"]
                    and row["pri_spec"] and row["adr_ln_1"] and row["cty"]):
                counts["invalid_provider"] += 1
                continue
            if not re.fullmatch(r"[0-9]{5}(?:-?[0-9]{4})?", row["zip"]):
                counts["invalid_provider"] += 1
                continue
            zip_code = row["zip"][:5]
            if zip_code not in points:
                counts["missing_centroid"] += 1
                continue
            if npi in seen:
                counts["duplicate_npi"] += 1
                continue
            seen.add(npi)
            name = row["pri_spec"].title()
            key = name.casefold()
            if key not in specialties:
                specialties[key] = "cms_" + str(uuid5(NAMESPACE_URL, key))
                execute("INSERT INTO specialties (id, name) VALUES (?, ?) ON CONFLICT (id) DO NOTHING",
                        (specialties[key], name))
            specialty = specialties[key]
            fields = (npi, row["frst_nm"], row["lst_nm"], row.get("cred", ""), specialty,
                      " ".join(filter(None, [row["adr_ln_1"], row.get("adr_ln_2", "")])),
                      row["cty"], row["st"].upper(), zip_code, row.get("phn_numbr", ""),
                      *points[zip_code])
            execute("""INSERT INTO providers
                (npi, first_name, last_name, credential, specialty_id, address, city, state, zip,
                 phone, latitude, longitude) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (npi) DO UPDATE SET first_name=excluded.first_name,
                last_name=excluded.last_name, credential=excluded.credential,
                specialty_id=excluded.specialty_id, address=excluded.address, city=excluded.city,
                state=excluded.state, zip=excluded.zip, phone=excluded.phone,
                latitude=excluded.latitude, longitude=excluded.longitude""", fields)
            # Never carry simulated insurance onto an imported public clinician.
            execute("DELETE FROM provider_insurance WHERE npi=? AND (source='demo' OR (source='cms' AND name='Medicare'))", (npi,))
            status = {"Y": "accepts", "M": "may_accept"}.get(row["ind_assgn"].upper())
            if status:
                execute("""INSERT INTO provider_insurance (npi, name, status, source)
                    VALUES (?, 'Medicare', ?, 'cms') ON CONFLICT (npi, name)
                    DO UPDATE SET status=excluded.status, source=excluded.source""", (npi, status))
            counts["providers"] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cms_csv", type=Path)
    parser.add_argument("zcta_file", type=Path)
    parser.add_argument("--state", default="NY", help="Two-letter state code (default NY)")
    parser.add_argument("--db", type=Path, help="Use this existing SQLite database instead of DATABASE_URL")
    args = parser.parse_args()
    url = None if args.db else os.getenv("DATABASE_URL")
    if not args.db and not url:
        parser.error("Set DATABASE_URL or provide --db for SQLite")
    if not re.fullmatch(r"[A-Za-z]{2}", args.state):
        parser.error("--state must be a two-letter state code")
    print(json.dumps(import_cms(args.cms_csv, args.zcta_file, url=url,
                               db_path=args.db, state=args.state), indent=2))
