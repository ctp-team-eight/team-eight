# Database

The PostgreSQL table definitions, plus the scripts that load data into them.

| Folder | What goes here |
|---|---|
| `migrations/` | Changes to the tables, saved in order so everyone's database matches |
| `imports/` | Scripts that load Synthea patients, CMS providers and other datasets |
| `seeds/` | Small sample data for testing and demos |
| `raw/` | Downloaded datasets on your own computer. Git ignores this folder |
| `output/` | Generated data on your own computer. Git ignores this folder |

**Commit the scripts and settings that produce the data, not the data itself.** The CMS file alone is 900 MB. Only use public or synthetic data, never real patient records.

**Connects to:** the backend, which reads and saves data using these tables. Tell the backend owner before renaming a table or column.

## Run the demo on PostgreSQL

Create a PostgreSQL database for MedAid and use a database user that can create or update its tables. From the repository root, set `DATABASE_URL` to its connection string and run:

```sh
./run-demo.sh --setup
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/checks/demo_a1c.sql
```

Run the SQL check in a second shell with the same connection string. It should return 29 readings and a mean of 7.77% for Maria's synthetic A1c history. The backend and the seed script both use `DATABASE_URL`. They default to the existing SQLite demo when it is unset.

The first PostgreSQL startup creates the schema and imports the synthetic seed. Later starts retain data in that database, including new accounts and live readings. Existing local SQLite data stays in its SQLite file. The same `DATABASE_URL` setting selects PostgreSQL in the Docker container.

To run the backend tests on PostgreSQL, set `MEDAID_TEST_DATABASE_URL` to a test database with permission to create schemas and run `backend/.venv/bin/python -m pytest backend/tests -q`. The fixture creates and drops its own test schema.
