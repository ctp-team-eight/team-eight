-- PostgreSQL has no SQLite rowid for breaking ties between entries in the same second.
ALTER TABLE access_log
    ADD COLUMN IF NOT EXISTS insert_order BIGINT GENERATED ALWAYS AS IDENTITY;
