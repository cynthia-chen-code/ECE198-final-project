CREATE TABLE IF NOT EXISTS public.admin (
    id             INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    username       TEXT NOT NULL UNIQUE,
    email          TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS public.participants (
    participant_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    age INTEGER CHECK (age BETWEEN 18 AND 120),
    diagnosis TEXT,
    limitations TEXT,
    resting_hr INTEGER CHECK (resting_hr BETWEEN 30 AND 120),
    max_hr INTEGER CHECK (max_hr BETWEEN 80 AND 240),
    schema_name TEXT UNIQUE
);

CREATE SEQUENCE IF NOT EXISTS public.patient_schema_seq;

CREATE OR REPLACE FUNCTION public.create_patient_tables(p_schema TEXT, p_participant_id TEXT)
RETURNS VOID
LANGUAGE plpgsql
AS $fn$
DECLARE
    old_path TEXT := current_setting('search_path');
BEGIN
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', p_schema);

    PERFORM set_config('search_path', quote_ident(p_schema), true);

    EXECUTE format($ddl$
        CREATE TABLE appointments (
            appt_id SERIAL PRIMARY KEY,
            participant_id TEXT NOT NULL DEFAULT %1$L
                REFERENCES public.participants (participant_id)
                CHECK (participant_id = %1$L),
            appt_datetime TIMESTAMP NOT NULL,
            appt_type TEXT NOT NULL,
            appt_status TEXT NOT NULL
                CHECK (appt_status IN ('attended', 'missed', 'cancelled', 'scheduled'))
        )
    $ddl$, p_participant_id);

    EXECUTE format($ddl$
        CREATE TABLE doses (
            dose_id TEXT PRIMARY KEY,
            participant_id TEXT NOT NULL DEFAULT %1$L
                REFERENCES public.participants (participant_id)
                CHECK (participant_id = %1$L),
            doses_type TEXT NOT NULL
                CHECK (doses_type IN ('aerobic', 'resistance', 'mobility', 'stretches')),
            category TEXT,
            exercise TEXT,
            dose_version INTEGER NOT NULL DEFAULT 1,
            dose_status TEXT NOT NULL CHECK (dose_status IN ('active', 'superseded')),
            created_date DATE NOT NULL DEFAULT CURRENT_DATE,
            approved_by TEXT,
            duration_min NUMERIC CHECK (duration_min > 0),
            intensity_low_bpm INTEGER CHECK (intensity_low_bpm > 0),
            intensity_high_bpm INTEGER CHECK (intensity_high_bpm > 0),
            load_kg NUMERIC,
            dose_sets INTEGER,
            reps INTEGER
        )
    $ddl$, p_participant_id);

    EXECUTE format($ddl$
        CREATE TABLE sessions (
            session_id SERIAL PRIMARY KEY,
            participant_id TEXT NOT NULL DEFAULT %1$L
                REFERENCES public.participants (participant_id)
                CHECK (participant_id = %1$L),
            session_date DATE NOT NULL,
            equipment TEXT,
            minutes_done NUMERIC CHECK (minutes_done >= 0),
            prescribed_min NUMERIC CHECK (prescribed_min >= 0),
            avg_hr NUMERIC,
            peak_hr INTEGER,
            min_in_zone NUMERIC,
            min_below_zone NUMERIC,
            min_above_zone NUMERIC,
            effort INTEGER CHECK (effort BETWEEN 1 AND 10),
            pain INTEGER CHECK (pain BETWEEN 0 AND 10),
            pain_location TEXT,
            participant_request TEXT,
            UNIQUE (participant_id, session_date)
        )
    $ddl$, p_participant_id);

    EXECUTE $ddl$
        CREATE TABLE resistance (
            resistance_id SERIAL PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES sessions (session_id),
            category TEXT,
            exercise TEXT,
            set_num INTEGER CHECK (set_num >= 1),
            reps_completed INTEGER CHECK (reps_completed >= 0),
            load_kg NUMERIC CHECK (load_kg >= 0),
            form_ok INTEGER CHECK (form_ok IN (0, 1))
        )
    $ddl$;

    EXECUTE format($ddl$
        CREATE TABLE suggestions (
            suggestion_id SERIAL PRIMARY KEY,
            participant_id TEXT NOT NULL DEFAULT %1$L
                REFERENCES public.participants (participant_id)
                CHECK (participant_id = %1$L),
            rule_name TEXT,
            reason TEXT,
            suggestion TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected')),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            decided_by TEXT,
            decided_at TIMESTAMP,
            target_dose_id TEXT REFERENCES doses (dose_id),
            proposed_change JSONB
        )
    $ddl$, p_participant_id);

    EXECUTE format($ddl$
        CREATE TABLE staff_notes (
            note_id SERIAL PRIMARY KEY,
            participant_id TEXT NOT NULL DEFAULT %1$L
                REFERENCES public.participants (participant_id)
                CHECK (participant_id = %1$L),
            appt_id INTEGER REFERENCES appointments (appt_id),
            author TEXT NOT NULL,
            author_role TEXT,
            note_date DATE NOT NULL DEFAULT CURRENT_DATE,
            note_text TEXT NOT NULL
        )
    $ddl$, p_participant_id);

    PERFORM set_config('search_path', old_path, true);
END;
$fn$;

CREATE OR REPLACE FUNCTION public.create_patient(
    p_participant_id TEXT,
    p_full_name TEXT,
    p_age INTEGER DEFAULT NULL,
    p_diagnosis TEXT DEFAULT NULL,
    p_limitations TEXT DEFAULT NULL,
    p_resting_hr INTEGER DEFAULT NULL,
    p_max_hr INTEGER DEFAULT NULL
)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    new_schema TEXT := 'patient_' || nextval('public.patient_schema_seq');
BEGIN
    INSERT INTO public.participants
        (participant_id, full_name, age, diagnosis, limitations,
         resting_hr, max_hr, schema_name)
    VALUES
        (p_participant_id, p_full_name, p_age, p_diagnosis, p_limitations,
         p_resting_hr, p_max_hr, new_schema);

    PERFORM public.create_patient_tables(new_schema, p_participant_id);

    RETURN new_schema;
END;
$fn$;

CREATE OR REPLACE FUNCTION public.drop_patient(p_participant_id TEXT)
RETURNS VOID
LANGUAGE plpgsql
AS $fn$
DECLARE
    s TEXT;
BEGIN
    SELECT schema_name INTO s FROM public.participants
    WHERE participant_id = p_participant_id;

    IF s IS NOT NULL THEN
        EXECUTE format('DROP SCHEMA %I CASCADE', s);
    END IF;
    DELETE FROM public.participants WHERE participant_id = p_participant_id;
END;
$fn$;

