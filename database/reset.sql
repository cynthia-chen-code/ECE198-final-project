-- Erases the CCCARE database contents so schema.sql + import_functions.sql
-- (+ demo_data.sql) can rebuild it from scratch.
-- Removes every patient_N schema, the shared tables, the functions and the id counter.
-- Doesn't touch the admin table.

DO $reset$
DECLARE s TEXT;
BEGIN
    FOR s IN SELECT nspname FROM pg_namespace WHERE nspname ~ '^patient_[0-9]+$' LOOP
        EXECUTE format('DROP SCHEMA %I CASCADE', s);
    END LOOP;
END
$reset$;

DROP TABLE IF EXISTS public.dose_registry, public.participants, public.staff CASCADE;
DROP SEQUENCE IF EXISTS public.patient_schema_seq;
DROP FUNCTION IF EXISTS public.create_patient_tables(TEXT);
DROP FUNCTION IF EXISTS public.create_patient(TEXT, TEXT, TEXT, DATE, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER);
DROP FUNCTION IF EXISTS public.drop_patient(TEXT);
DROP FUNCTION IF EXISTS public.dose_registry_sync();
DROP FUNCTION IF EXISTS public.import_row(TEXT, JSONB);
DROP FUNCTION IF EXISTS public.add_session(TEXT, JSONB, JSONB);
