-- MedAid schema, version 4: what the patient enters for the fitness estimate, and the history
-- of heart-rate recovery results. Shared by SQLite and PostgreSQL, and safe to run again (the
-- PostgreSQL startup applies every migration each time).
--
-- patients already has birth_date and sex, but height and weight are new. Everything the
-- patient enters lives here instead of in patients: deleting an account leaves the synthetic
-- patient record for the next person who signs up, and they must not inherit someone's edits.

CREATE TABLE IF NOT EXISTS fitness_profiles (
    patient_id    TEXT PRIMARY KEY REFERENCES patients(id) ON DELETE CASCADE,
    birth_date    TEXT,                       -- YYYY-MM-DD; null: use patients.birth_date
    sex           TEXT,                       -- female or male; null: use patients.sex
    height_cm     DOUBLE PRECISION,           -- null until the patient enters it
    weight_kg     DOUBLE PRECISION,           -- null: use the latest body-weight lab (LOINC 29463-7)
    updated_at    TEXT NOT NULL               -- ISO 8601 UTC, ending in Z
);

-- One row per recovery the live page showed as a result. The page asks every 2 seconds and the
-- result improves as more of the recovery comes in, so the row for a recovery is updated in
-- place, never duplicated: a recovery is identified by its peak time.
CREATE TABLE IF NOT EXISTS recovery_sessions (
    id            TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    peak_at       TEXT NOT NULL,              -- ISO 8601 UTC with milliseconds, ending in Z
    saved_at      TEXT NOT NULL,              -- when the row was last updated
    source        TEXT NOT NULL,              -- strap, simulated or demo
    peak_bpm      DOUBLE PRECISION NOT NULL,
    hrr60         DOUBLE PRECISION NOT NULL,  -- drop in the first 60 s, bpm
    hrr60_kind    TEXT NOT NULL,              -- measured, or curve (before 60 s had passed)
    tau_s         DOUBLE PRECISION NOT NULL,  -- recovery time constant
    tau_se_s      DOUBLE PRECISION NOT NULL,
    rest_bpm      DOUBLE PRECISION NOT NULL,  -- where the fitted curve levels off
    r_squared     DOUBLE PRECISION NOT NULL,
    n_readings    INTEGER NOT NULL,
    engine_status TEXT NOT NULL,              -- ok: only results shown to the patient are saved
    -- The fitness estimate at the time, or null if the profile was incomplete.
    vo2max_estimate DOUBLE PRECISION,
    vo2max_low      DOUBLE PRECISION,
    vo2max_high     DOUBLE PRECISION,
    model_version   TEXT,                     -- the model's trained_on date ("placeholder" for fakes)
    UNIQUE (patient_id, peak_at)
);
CREATE INDEX IF NOT EXISTS ix_recovery_sessions_patient ON recovery_sessions (patient_id, peak_at);
