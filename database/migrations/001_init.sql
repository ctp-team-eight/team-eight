-- MedAid schema, version 1.
-- Shared by SQLite and PostgreSQL. Identifiers and timestamps are stored as text
-- so the backend can use the same application representations in both databases.

CREATE TABLE IF NOT EXISTS patients (
    id            TEXT PRIMARY KEY,           -- UUID
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    birth_date    TEXT NOT NULL,              -- YYYY-MM-DD
    sex           TEXT NOT NULL,
    zip           TEXT NOT NULL
);

-- A login account. Each account is linked to exactly one synthetic patient.
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    patient_id    TEXT NOT NULL UNIQUE REFERENCES patients(id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash    TEXT PRIMARY KEY,           -- SHA-256 of the cookie value
    user_id       TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at    TEXT NOT NULL
);

-- Lab and vital sign readings, coded with LOINC.
CREATE TABLE IF NOT EXISTS observations (
    id            TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    code          TEXT NOT NULL,              -- LOINC, such as 4548-4
    display_name  TEXT NOT NULL,
    value         DOUBLE PRECISION NOT NULL,
    unit          TEXT NOT NULL,
    effective_date TEXT NOT NULL              -- YYYY-MM-DD
);
CREATE INDEX IF NOT EXISTS ix_observations_patient_code
    ON observations (patient_id, code, effective_date);

CREATE TABLE IF NOT EXISTS encounters (
    id            TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    encounter_date TEXT NOT NULL,
    encounter_type TEXT NOT NULL,             -- wellness, ambulatory, emergency, ...
    reason        TEXT NOT NULL,
    provider_name TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_encounters_patient ON encounters (patient_id, encounter_date);

CREATE TABLE IF NOT EXISTS specialties (
    id            TEXT PRIMARY KEY,           -- snake_case slug
    name          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS providers (
    npi           TEXT PRIMARY KEY,           -- always a string
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    credential    TEXT NOT NULL,
    specialty_id  TEXT NOT NULL REFERENCES specialties(id),
    address       TEXT NOT NULL,
    city          TEXT NOT NULL,
    state         TEXT NOT NULL,
    zip           TEXT NOT NULL,
    phone         TEXT NOT NULL,
    latitude      DOUBLE PRECISION NOT NULL,
    longitude     DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS provider_insurance (
    npi           TEXT NOT NULL REFERENCES providers(npi) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    status        TEXT NOT NULL,              -- accepts, may_accept, in_network
    source        TEXT NOT NULL,              -- cms or demo
    PRIMARY KEY (npi, name)
);

-- Zip centroids for the radius search.
CREATE TABLE IF NOT EXISTS zip_codes (
    zip           TEXT PRIMARY KEY,
    latitude      DOUBLE PRECISION NOT NULL,
    longitude     DOUBLE PRECISION NOT NULL
);

-- Every read of patient data, shown on the My Data page.
CREATE TABLE IF NOT EXISTS access_log (
    id            TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    accessed_at   TEXT NOT NULL,              -- ISO 8601 UTC, ending in Z
    actor         TEXT NOT NULL,              -- who read it, such as "you"
    resource      TEXT NOT NULL               -- what was read, such as "observations"
);
CREATE INDEX IF NOT EXISTS ix_access_log_patient ON access_log (patient_id, accessed_at);
