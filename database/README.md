# Database

The SQLite and PostgreSQL table definitions and the scripts that load data into them.

| Folder | What goes here |
|---|---|
| `migrations/` | Changes to the tables, saved in order so everyone's database matches |
| `imports/` | Scripts that load Synthea patients, CMS providers and other datasets |
| `seeds/` | Small sample data for testing and demos |
| `raw/` | Downloaded datasets on your own computer. Git ignores this folder |
| `output/` | Generated data on your own computer. Git ignores this folder |

**Commit the scripts and settings that produce the data, not the data itself.** The CMS file alone is 900 MB. Only use public or synthetic data, never real patient records.

**Connects to:** the backend, which reads and saves data using these tables. Tell the backend owner before renaming a table or column.

**Fitness tables** (`migrations/004_fitness.sql`): `fitness_profiles` holds what a patient enters for the fitness estimate (height, weight, and corrections to birth date or sex), kept apart from `patients` so deleting an account leaves the synthetic record untouched. `recovery_sessions` holds one row per heart-rate recovery result the live page showed. The demo seed gives James a height, a weight and 8 weekly recovery sessions labeled `source = "demo"` (synthetic).

## Run the demo on PostgreSQL

Create a PostgreSQL database for MedAid and use a database user that can create or update its tables. From the repository root, set `DATABASE_URL` to its connection string and run:

```sh
./run-demo.sh --setup
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/checks/demo_a1c.sql
```

Run the SQL check in a second shell with the same connection string. It should return 29 readings and a mean of 7.77% for Maria's synthetic A1c history. The backend and the seed script both use `DATABASE_URL`. They default to the existing SQLite demo when it is unset.

The first PostgreSQL startup creates the schema and imports the synthetic seed. Later starts retain data in that database, including new accounts and live readings. Existing local SQLite data stays in its SQLite file. The same `DATABASE_URL` setting selects PostgreSQL in the Docker container.

To run the backend tests on PostgreSQL, set `MEDAID_TEST_DATABASE_URL` to a test database with permission to create schemas and run `backend/.venv/bin/python -m pytest backend/tests -q`. The fixture creates and drops its own test schema.

## Import Synthea patient histories

Download the **100 Sample Synthetic Patient Records, CSV** archive from the
[Synthea downloads page](https://synthetichealth.github.io/downloads.html).
Extract it under `database/raw/synthea/`. Use the directory containing
`patients.csv`, `encounters.csv`, and `observations.csv` as the argument.
Include `providers.csv` to display synthetic clinician names on visits.

From the repository root, use the backend environment created by
`./run-demo.sh --setup`. For PostgreSQL, export `DATABASE_URL` as described above.
Initialize the database first so it contains the schema and the usual demo accounts.

```sh
backend/.venv/bin/python database/seeds/seed_demo.py
backend/.venv/bin/python database/imports/import_synthea.py database/raw/synthea
```

For the SQLite demo, use the existing database instead. This takes precedence
if `DATABASE_URL` is also set:

```sh
backend/.venv/bin/python database/imports/import_synthea.py database/raw/synthea --db database/output/medaid.db
```

The SQLite seed script replaces the target database, and `run-demo.sh` runs the
seed script at startup. See [Use all three datasets together](#use-all-three-datasets-together)
to keep an imported SQLite database across restarts.

Both database options preserve existing accounts and histories, reject missing
database paths, and roll back the complete import on malformed records. Verify
the CSV import behavior with:

```sh
backend/.venv/bin/python -m pytest database/checks/test_import_synthea.py -q
```

The output counts newly inserted patients, encounters, and observations. Running
the same export again inserts zero new rows. Stable IDs keep imported histories
separate from the demo seed. Importing adds records and does not refresh or
delete earlier records. The entire import rolls back if a required file,
reference, date, or numeric value is invalid.

The importer retains numeric observations for the trend charts and reports
text results under `non_numeric`. It reports skipped numeric rows under
`mixed_unit_rows` when one patient's code has conflicting units in the input or
database. Observation identity uses the patient, encounter, original timestamp,
code, numeric value, and unit. Identical readings collapse to one record.
MedAid displays the calendar date. Missing clinician names display as
“Unknown provider”. Imported patients are available through the existing demo
signup flow. Existing logins keep their original histories.

### Verify the full Synthea sample on SQLite

After unpacking the official CSV sample and installing the backend dependencies
and engine, run from the repository root:

```sh
SYNTHEA_CSV_DIR=database/raw/synthea PYTHONPATH=backend backend/.venv/bin/python -m pytest database/checks backend/tests -q
```

The optional full-sample test creates a temporary seeded database, imports twice,
checks that accounts are preserved and references are valid, and signs up through
the API to verify an imported patient's paginated history, visits, exposure, and
yearly trends. It checks the exposure against an independent trapezoid calculation.
Without `SYNTHEA_CSV_DIR`, this dataset-dependent test is skipped.

The official CSV sample was verified with 112 patients, 7,548 encounters, and
53,498 numeric observations inserted. A repeat import inserted zero records.
It reported 30,790 nonnumeric observations and 1,845 conflicting-unit rows as
skipped. Raw CSVs and generated databases are not committed.

## Import public CMS providers

Download and extract these public files into `database/raw/`:

- [CMS National Downloadable File](https://data.cms.gov/provider-data/dataset/mj5m-pzi6), the clinician CSV.
- [2025 Census Gazetteer files](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2025.html), the national ZIP Code Tabulation Areas (ZCTA) ZIP archive.

For a new database, run `./run-demo.sh --setup` to initialize it. For an
existing demo database, run the importer directly with the backend Python environment:

```sh
backend/.venv/bin/python database/imports/import_cms.py database/raw/DAC_NationalDownloadableFile.csv database/raw/2025_Gaz_zcta_national.txt
```

`DATABASE_URL` selects PostgreSQL. For the existing SQLite demo, append
`--db database/output/medaid.db`. New York is the default; `--state NJ` selects
another state. The importer accepts current CMS column names and older
abbreviated names, plus tab-delimited or pipe-delimited Census files.

The current schema holds one address and one primary specialty per NPI, so the
first usable row per clinician in file order wins. Reruns update those providers
without duplicates. Providers absent from a later file remain in the database.
Rows outside the selected state, invalid provider details, duplicate NPIs, and
ZIPs without a Census coordinate are counted in the output. Distances use ZCTA
representative points and give an approximate distance between ZIP areas. ZIPs remain
strings, including leading zeros.

Only the CMS individual Medicare assignment indicator is used: `Y` becomes
`accepts`, `M` becomes `may_accept`, and blank or unknown values make no claim.
Imported Medicare entries use `source="cms"`. The app includes both statuses
in the Medicare filter. Confirm coverage with the provider and insurer. Demo
insurance for a matching NPI is cleared. Other demo listings, patient records,
and accounts are preserved. A malformed file rolls back the whole import,
including ZIP updates. Keep downloaded files under `database/raw/`.

Run the focused import checks:

```sh
backend/.venv/bin/python -m pytest database/checks/test_import_cms.py -q
```

They use temporary SQLite databases by default. Set `MEDAID_TEST_DATABASE_URL`
to run the same checks in isolated PostgreSQL schemas.

## Use all three datasets together

Run both importers against the same initialized database. For PostgreSQL,
export the same `DATABASE_URL` for the seed, both imports, and the app. For
SQLite, use a dedicated file. Run the following from the repository root after
setting up the backend environment and downloading the source files above.

```sh
db="$PWD/database/output/medaid-imports.db"
# Initialize only when creating the database for the first time.
test -f "$db" || backend/.venv/bin/python database/seeds/seed_demo.py --db "$db"
backend/.venv/bin/python database/imports/import_synthea.py database/raw/synthea --db "$db"
backend/.venv/bin/python database/imports/import_cms.py database/raw/DAC_NationalDownloadableFile.csv database/raw/2025_Gaz_zcta_national.txt --db "$db"
```

Start the backend directly so the imported SQLite file is reused. Start the
frontend in a second terminal from the repository root.

```sh
(cd backend && env -u DATABASE_URL MEDAID_DB="$db" .venv/bin/uvicorn app.main:app --port 8000)
```

```sh
(cd frontend && npm run dev)
```

To check the combined load, sign up to claim an imported synthetic patient and
open their visits and lab trends. You may need to claim the remaining seeded
patients first. In **Find providers**, choose **Cardiovascular Disease (Cardiology)**,
enter ZIP `10001`, set the radius to five miles, and select **Accepts Medicare**.
Look for the **CMS** label next to Medicare in the results.

The combined validation on SQLite and PostgreSQL imported 112 synthetic patients,
7,548 encounters, 53,498 numeric observations, 115,548 New York clinicians, and
33,791 Census ZIP areas. Repeating both imports preserved the existing accounts
and histories and produced no duplicate rows. The cardiology search returned
492 matches with the tested release. Provider totals can change with newer CMS files.
