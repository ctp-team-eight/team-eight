-- Compare the seeded demo on SQLite and PostgreSQL before switching the backend.
-- From the repo root, after seeding the chosen database:
--   sqlite3 database/output/medaid.db < database/checks/demo_a1c.sql
--   psql "$DATABASE_URL" -f database/checks/demo_a1c.sql
-- Expected for the current seed: 29 readings, 2019-02-09 to 2026-09-10,
-- with an arithmetic mean of 7.77 percent (rounded to two decimal places).
SELECT COUNT(*) AS reading_count,
       MIN(o.effective_date) AS first_reading,
       MAX(o.effective_date) AS last_reading,
       ROUND(CAST(AVG(o.value) AS NUMERIC), 2) AS mean_a1c_percent
FROM observations AS o
JOIN users AS u ON u.patient_id = o.patient_id
WHERE u.email = 'maria@medaid.test'
  AND o.code = '4548-4'
  AND o.unit = '%';
