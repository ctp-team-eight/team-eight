-- MedAid schema, version 2: live readings from a wearable (a Bluetooth heart-rate strap).
-- Kept apart from observations, which are lab results with a date only. These are timed
-- to the millisecond, by the server's clock.

CREATE TABLE IF NOT EXISTS live_readings (
    id            TEXT PRIMARY KEY,
    patient_id    TEXT NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
    recorded_at   TEXT NOT NULL,              -- ISO 8601 UTC with milliseconds, ending in Z
    bpm           INTEGER NOT NULL,           -- heart rate, beats per minute
    source        TEXT NOT NULL               -- strap or simulated
);
CREATE INDEX IF NOT EXISTS ix_live_readings_patient ON live_readings (patient_id, recorded_at);
