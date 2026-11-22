-- =====================================================================
-- CCCare schema (revised)
-- Requires PostgreSQL 11+. Run as the owner/superuser role.
-- Creating the cccare_app role needs the CREATEROLE privilege; if you
-- can't have that, create the role by hand and remove the DO block.
-- After running: GRANT cccare_app TO <your_flask_login_role>;
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. Application role 
-- ---------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cccare_app') THEN
        CREATE ROLE cccare_app NOLOGIN;
    END IF;
END
$$;

-- ---------------------------------------------------------------------
-- 1. Public tables
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.admin (
    id             INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    username       TEXT NOT NULL UNIQUE,
    email          TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS public.participants (
    participant_id TEXT PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    date_of_birth DATE CHECK (date_of_birth <= CURRENT_DATE),
    phone TEXT,
    email TEXT,
    street TEXT,
    city TEXT,
    province TEXT,
    postal_code TEXT,
    limitations TEXT,
    resting_hr INTEGER CHECK (resting_hr BETWEEN 30 AND 120),
    max_hr INTEGER CHECK (max_hr BETWEEN 80 AND 240),
    schema_name TEXT UNIQUE,
    CONSTRAINT participants_hr_order CHECK (max_hr > resting_hr)
);

-- Issue 3: add the HR-order constraint to databases created before this revision
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'participants_hr_order'
          AND conrelid = 'public.participants'::regclass
    ) THEN
        ALTER TABLE public.participants
            ADD CONSTRAINT participants_hr_order CHECK (max_hr > resting_hr);
    END IF;
END
$$;

-- Issue 8: staff gets contact fields and duplicate protection
CREATE TABLE IF NOT EXISTS public.staff (
    staff_id SERIAL PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    role TEXT,
    email TEXT,
    phone TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE public.staff ADD COLUMN IF NOT EXISTS email TEXT;
ALTER TABLE public.staff ADD COLUMN IF NOT EXISTS phone TEXT;
ALTER TABLE public.staff ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE public.staff ADD COLUMN IF NOT EXISTS created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP;

-- Same email (case-insensitive) can't be registered twice
CREATE UNIQUE INDEX IF NOT EXISTS staff_email_uniq
    ON public.staff (lower(email)) WHERE email IS NOT NULL;

-- Staff without an email can't be duplicated by name + role
CREATE UNIQUE INDEX IF NOT EXISTS staff_name_role_uniq
    ON public.staff (lower(first_name), lower(last_name), COALESCE(lower(role), ''))
    WHERE email IS NULL;

CREATE SEQUENCE IF NOT EXISTS public.patient_schema_seq;

-- Issue 6: dose_id must be unique across ALL patients, not just per schema.
-- Every row in <patient>.doses is mirrored here by a trigger, so a collision
-- with another patient's dose_id raises unique_violation.
CREATE TABLE IF NOT EXISTS public.dose_registry (
    dose_id     TEXT PRIMARY KEY,
    schema_name TEXT NOT NULL
        REFERENCES public.participants (schema_name) ON DELETE CASCADE
);

CREATE OR REPLACE FUNCTION public.dose_registry_sync()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO public.dose_registry (dose_id, schema_name)
        VALUES (NEW.dose_id, TG_TABLE_SCHEMA);
        RETURN NEW;
    ELSIF TG_OP = 'UPDATE' THEN
        IF NEW.dose_id <> OLD.dose_id THEN
            UPDATE public.dose_registry
               SET dose_id = NEW.dose_id
             WHERE dose_id = OLD.dose_id AND schema_name = TG_TABLE_SCHEMA;
        END IF;
        RETURN NEW;
    ELSE
        DELETE FROM public.dose_registry
         WHERE dose_id = OLD.dose_id AND schema_name = TG_TABLE_SCHEMA;
        RETURN OLD;
    END IF;
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'dose_id % is already used by another participant', NEW.dose_id
            USING ERRCODE = 'unique_violation';
END;
$fn$;

-- ---------------------------------------------------------------------
-- 2. Per-patient tables
-- Issue 1: every object is schema-qualified with %I, no search_path swapping.
-- Issue 2: everything is IF NOT EXISTS, so the function is re-runnable.
-- Issue 5: participant_id removed; the schema itself identifies the patient
--          (look it up via public.participants.schema_name).
-- ---------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.create_patient_tables(TEXT, TEXT);

CREATE OR REPLACE FUNCTION public.create_patient_tables(p_schema TEXT)
RETURNS VOID
LANGUAGE plpgsql
AS $fn$
BEGIN
    EXECUTE format('CREATE SCHEMA IF NOT EXISTS %I', p_schema);

    -- appointments -----------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.appointments (
            appt_id SERIAL PRIMARY KEY,
            appt_datetime TIMESTAMP NOT NULL,
            appt_type TEXT NOT NULL,
            appt_status TEXT NOT NULL
                CHECK (appt_status IN ('attended', 'missed', 'cancelled', 'scheduled'))
        )
    $ddl$, p_schema);

    -- doses ------------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.doses (
            dose_id TEXT PRIMARY KEY,
            doses_type TEXT NOT NULL
                CHECK (doses_type IN ('aerobic', 'resistance', 'mobility', 'stretches')),
            category TEXT,
            exercise TEXT,
            dose_version INTEGER NOT NULL DEFAULT 1 CHECK (dose_version >= 1),
            dose_status TEXT NOT NULL CHECK (dose_status IN ('active', 'superseded')),
            created_date DATE NOT NULL DEFAULT CURRENT_DATE,
            approved_by_staff_id INTEGER REFERENCES public.staff (staff_id),
            duration_min NUMERIC CHECK (duration_min > 0),
            intensity_low_bpm INTEGER CHECK (intensity_low_bpm > 0),
            intensity_high_bpm INTEGER CHECK (intensity_high_bpm > 0),
            load_kg NUMERIC,
            dose_sets INTEGER,
            reps INTEGER,
            CONSTRAINT doses_intensity_order
                CHECK (intensity_low_bpm <= intensity_high_bpm)
        )
    $ddl$, p_schema);

    -- Issue 3: at most one active dose per type/category/exercise,
    -- and no duplicate version numbers for the same dose.
    EXECUTE format($ddl$
        CREATE UNIQUE INDEX IF NOT EXISTS doses_one_active
            ON %1$I.doses (doses_type, COALESCE(category, ''), COALESCE(exercise, ''))
            WHERE dose_status = 'active'
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE UNIQUE INDEX IF NOT EXISTS doses_version_uniq
            ON %1$I.doses (doses_type, COALESCE(category, ''), COALESCE(exercise, ''), dose_version)
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS doses_approved_by_idx
            ON %1$I.doses (approved_by_staff_id)
    $ddl$, p_schema);

    -- Issue 6: keep public.dose_registry in sync
    EXECUTE format('DROP TRIGGER IF EXISTS doses_registry_sync ON %1$I.doses', p_schema);
    EXECUTE format($ddl$
        CREATE TRIGGER doses_registry_sync
            AFTER INSERT OR UPDATE OF dose_id OR DELETE ON %1$I.doses
            FOR EACH ROW EXECUTE FUNCTION public.dose_registry_sync()
    $ddl$, p_schema);

    -- sessions ---------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.sessions (
            session_id SERIAL PRIMARY KEY,
            session_date DATE NOT NULL UNIQUE,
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
            -- zone minutes can't exceed minutes done (0.5 min tolerance for rounding)
            CONSTRAINT sessions_zone_minutes_chk CHECK (
                minutes_done IS NULL OR
                COALESCE(min_in_zone, 0) + COALESCE(min_below_zone, 0)
                    + COALESCE(min_above_zone, 0) <= minutes_done + 0.5
            )
        )
    $ddl$, p_schema);

    -- resistance -------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.resistance (
            resistance_id SERIAL PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES %1$I.sessions (session_id),
            category TEXT,
            exercise TEXT,
            set_num INTEGER CHECK (set_num >= 1),
            reps_completed INTEGER CHECK (reps_completed >= 0),
            load_kg NUMERIC CHECK (load_kg >= 0),
            form_ok INTEGER CHECK (form_ok IN (0, 1))
        )
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS resistance_session_idx
            ON %1$I.resistance (session_id)
    $ddl$, p_schema);

    -- suggestions ------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.suggestions (
            suggestion_id SERIAL PRIMARY KEY,
            rule_name TEXT,
            reason TEXT,
            suggestion TEXT,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'approved', 'rejected')),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            decided_by_staff_id INTEGER REFERENCES public.staff (staff_id),
            decided_at TIMESTAMP,
            target_dose_id TEXT REFERENCES %1$I.doses (dose_id),
            proposed_change JSONB
        )
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS suggestions_target_dose_idx
            ON %1$I.suggestions (target_dose_id)
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS suggestions_decided_by_idx
            ON %1$I.suggestions (decided_by_staff_id)
    $ddl$, p_schema);

    -- staff_notes ------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.staff_notes (
            note_id SERIAL PRIMARY KEY,
            appt_id INTEGER REFERENCES %1$I.appointments (appt_id),
            author_staff_id INTEGER NOT NULL REFERENCES public.staff (staff_id),
            author_role TEXT,
            note_date DATE NOT NULL DEFAULT CURRENT_DATE,
            note_text TEXT NOT NULL
        )
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS staff_notes_appt_idx
            ON %1$I.staff_notes (appt_id)
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS staff_notes_author_idx
            ON %1$I.staff_notes (author_staff_id)
    $ddl$, p_schema);

    -- emergency_contacts -----------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.emergency_contacts (
            contact_id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            relationship TEXT,
            phone TEXT NOT NULL
        )
    $ddl$, p_schema);

    -- conditions -------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.conditions (
            condition_id SERIAL PRIMARY KEY,
            condition_name TEXT NOT NULL,
            date_diagnosed DATE,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'resolved')),
            notes TEXT
        )
    $ddl$, p_schema);

    -- medications ------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.medications (
            medication_id SERIAL PRIMARY KEY,
            medication_name TEXT NOT NULL,
            dose TEXT,
            start_date DATE,
            affects_heart_rate BOOLEAN NOT NULL DEFAULT FALSE
        )
    $ddl$, p_schema);

    -- referrals --------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.referrals (
            referral_id SERIAL PRIMARY KEY,
            referring_doctor TEXT,
            referral_date DATE,
            reason TEXT
        )
    $ddl$, p_schema);

    -- assessments ------------------------------------------------------
    EXECUTE format($ddl$
        CREATE TABLE IF NOT EXISTS %1$I.assessments (
            assessment_id SERIAL PRIMARY KEY,
            appt_id INTEGER REFERENCES %1$I.appointments (appt_id),
            assessment_date DATE NOT NULL,
            systolic_bp INTEGER CHECK (systolic_bp > 0),
            diastolic_bp INTEGER CHECK (diastolic_bp > 0),
            height_cm NUMERIC CHECK (height_cm > 0),
            weight_kg NUMERIC CHECK (weight_kg > 0),
            walk_test_m NUMERIC CHECK (walk_test_m >= 0),
            CHECK (systolic_bp > diastolic_bp)
        )
    $ddl$, p_schema);

    EXECUTE format($ddl$
        CREATE INDEX IF NOT EXISTS assessments_appt_idx
            ON %1$I.assessments (appt_id)
    $ddl$, p_schema);

    -- Issue 7: privileges for the Flask role on this schema ------------
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO cccare_app', p_schema);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO cccare_app', p_schema);
    EXECUTE format('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO cccare_app', p_schema);
END;
$fn$;

-- ---------------------------------------------------------------------
-- 3. create_patient / drop_patient
-- SECURITY DEFINER so the Flask role does not need CREATE on the database.
-- ---------------------------------------------------------------------
DROP FUNCTION IF EXISTS public.create_patient(TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, INTEGER);

CREATE OR REPLACE FUNCTION public.create_patient(
    p_participant_id TEXT,
    p_first_name TEXT,
    p_last_name TEXT,
    p_date_of_birth DATE DEFAULT NULL,
    p_phone TEXT DEFAULT NULL,
    p_email TEXT DEFAULT NULL,
    p_street TEXT DEFAULT NULL,
    p_city TEXT DEFAULT NULL,
    p_province TEXT DEFAULT NULL,
    p_postal_code TEXT DEFAULT NULL,
    p_limitations TEXT DEFAULT NULL,
    p_resting_hr INTEGER DEFAULT NULL,
    p_max_hr INTEGER DEFAULT NULL
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
DECLARE
    new_schema TEXT := 'patient_' || nextval('public.patient_schema_seq');
BEGIN
    INSERT INTO public.participants
        (participant_id, first_name, last_name, date_of_birth, phone, email,
         street, city, province, postal_code, limitations,
         resting_hr, max_hr, schema_name)
    VALUES
        (p_participant_id, p_first_name, p_last_name, p_date_of_birth, p_phone, p_email,
         p_street, p_city, p_province, p_postal_code, p_limitations,
         p_resting_hr, p_max_hr, new_schema);

    PERFORM public.create_patient_tables(new_schema);

    RETURN new_schema;
END;
$fn$;

CREATE OR REPLACE FUNCTION public.drop_patient(p_participant_id TEXT)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $fn$
DECLARE
    s TEXT;
BEGIN
    SELECT schema_name INTO s FROM public.participants
    WHERE participant_id = p_participant_id;

    IF s IS NOT NULL THEN
        EXECUTE format('DROP SCHEMA %I CASCADE', s);
    END IF;

    -- dose_registry rows go with it (ON DELETE CASCADE on schema_name)
    DELETE FROM public.participants WHERE participant_id = p_participant_id;
END;
$fn$;

-- ---------------------------------------------------------------------
-- 4. Grants on public objects (Issue 7)
-- ---------------------------------------------------------------------
REVOKE ALL ON FUNCTION public.create_patient_tables(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.dose_registry_sync() FROM PUBLIC;
REVOKE ALL ON FUNCTION public.drop_patient(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.create_patient(
    TEXT, TEXT, TEXT, DATE, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER
) FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO cccare_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.participants, public.staff TO cccare_app;
GRANT SELECT, INSERT, UPDATE ON public.admin TO cccare_app;
GRANT SELECT ON public.dose_registry TO cccare_app;
GRANT USAGE, SELECT ON SEQUENCE public.staff_staff_id_seq TO cccare_app;
GRANT EXECUTE ON FUNCTION public.drop_patient(TEXT) TO cccare_app;
GRANT EXECUTE ON FUNCTION public.create_patient(
    TEXT, TEXT, TEXT, DATE, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER, INTEGER
) TO cccare_app;
