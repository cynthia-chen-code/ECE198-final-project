-- CSV import for CCCARE (run this after schema.sql).
-- One function does the work for a single CSV row:
--     SELECT public.import_row('sessions', '{"participant_id": "P001", "session_date": "2026-09-22", ...}');
-- The first argument says which CSV the row came from:
--     participants, appointments, doses, sessions, resistance
-- The second is the row as JSON (column name -> value). Empty cells should be sent as null.
-- It never crashes. It returns one line of text:
--     'inserted'
--     'skipped: <why>'   (the row is already there, so importing the same file twice is safe)
--     'error: <clear message>'   (the row was rejected and nothing was saved for it)
-- Import order matters: participants first, then the rest (each patient's data lives in
-- that patient's own schema, which is created when the participant is imported).

CREATE OR REPLACE FUNCTION public.import_row(p_kind TEXT, p_row JSONB)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    pid    TEXT := NULLIF(trim(p_row ->> 'participant_id'), '');
    sch    TEXT;
    sid    INTEGER;
    n      INTEGER;
    cname  TEXT;
BEGIN
    IF p_kind NOT IN ('participants', 'appointments', 'doses', 'sessions', 'resistance') THEN
        RETURN 'error: unknown file type "' || coalesce(p_kind, '') || '"';
    END IF;
    IF pid IS NULL THEN
        RETURN 'error: participant_id is empty';
    END IF;

    -- participants: create the patient and their tables 
    IF p_kind = 'participants' THEN
        IF EXISTS (SELECT 1 FROM public.participants WHERE participant_id = pid) THEN
            RETURN 'skipped: participant ' || pid || ' already exists';
        END IF;
        PERFORM public.create_patient(
            pid,
            p_row ->> 'first_name',
            p_row ->> 'last_name',
            (p_row ->> 'date_of_birth')::DATE,
            p_row ->> 'phone', p_row ->> 'email', p_row ->> 'street', p_row ->> 'city',
            p_row ->> 'province', p_row ->> 'postal_code', p_row ->> 'limitations',
            (p_row ->> 'resting_hr')::INTEGER, (p_row ->> 'max_hr')::INTEGER);
        RETURN 'inserted';
    END IF;

    -- everything else needs the patient to exist already
    SELECT schema_name INTO sch FROM public.participants WHERE participant_id = pid;
    IF sch IS NULL THEN
        RETURN 'error: participant ' || pid || ' does not exist (import participants.csv first)';
    END IF;

    --  appointments 
    IF p_kind = 'appointments' THEN
        EXECUTE format('SELECT count(*) FROM %I.appointments WHERE appt_datetime = $1::TIMESTAMP', sch)
            INTO n USING p_row ->> 'appt_datetime';
        IF n > 0 THEN
            RETURN 'skipped: ' || pid || ' already has an appointment at ' || (p_row ->> 'appt_datetime');
        END IF;
        EXECUTE format('INSERT INTO %I.appointments (appt_datetime, appt_type, appt_status)
                        SELECT appt_datetime, appt_type, appt_status
                        FROM jsonb_populate_record(NULL::%I.appointments, $1)', sch, sch) USING p_row;

    -- doses 
    ELSIF p_kind = 'doses' THEN
        EXECUTE format('SELECT count(*) FROM %I.doses WHERE dose_id = $1', sch)
            INTO n USING p_row ->> 'dose_id';
        IF n > 0 THEN
            RETURN 'skipped: dose ' || (p_row ->> 'dose_id') || ' already exists for ' || pid;
        END IF;
        EXECUTE format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_version, dose_status,
                                 created_date, duration_min, intensity_low_bpm, intensity_high_bpm,
                                 load_kg, dose_sets, reps)
                        SELECT dose_id, doses_type, category, exercise, coalesce(dose_version, 1), dose_status,
                               coalesce(created_date, CURRENT_DATE), duration_min, intensity_low_bpm,
                               intensity_high_bpm, load_kg, dose_sets, reps
                        FROM jsonb_populate_record(NULL::%I.doses, $1)', sch, sch) USING p_row;

    -- sessions 
    ELSIF p_kind = 'sessions' THEN
        EXECUTE format('SELECT count(*) FROM %I.sessions WHERE session_date = $1::DATE', sch)
            INTO n USING p_row ->> 'session_date';
        IF n > 0 THEN
            RETURN 'skipped: ' || pid || ' already has a session on ' || (p_row ->> 'session_date');
        END IF;
        EXECUTE format('INSERT INTO %I.sessions (session_date, equipment, minutes_done, prescribed_min, avg_hr,
                                 peak_hr, min_in_zone, min_below_zone, min_above_zone, effort, pain,
                                 pain_location, participant_request)
                        SELECT session_date, equipment, minutes_done, prescribed_min, avg_hr, peak_hr,
                               min_in_zone, min_below_zone, min_above_zone, effort, pain, pain_location,
                               participant_request
                        FROM jsonb_populate_record(NULL::%I.sessions, $1)', sch, sch) USING p_row;

    -- resistance sets (linked to a session by date)
    ELSE
        EXECUTE format('SELECT session_id FROM %I.sessions WHERE session_date = $1::DATE', sch)
            INTO sid USING p_row ->> 'session_date';
        IF sid IS NULL THEN
            RETURN 'error: ' || pid || ' has no session on ' || coalesce(p_row ->> 'session_date', '(no date)')
                   || ' (import sessions.csv first)';
        END IF;
        EXECUTE format('SELECT count(*) FROM %I.resistance WHERE session_id = $1 AND exercise = $2 AND set_num = $3::INTEGER', sch)
            INTO n USING sid, p_row ->> 'exercise', p_row ->> 'set_num';
        IF n > 0 THEN
            RETURN 'skipped: set ' || (p_row ->> 'set_num') || ' of ' || (p_row ->> 'exercise')
                   || ' on ' || (p_row ->> 'session_date') || ' already exists';
        END IF;
        EXECUTE format('INSERT INTO %I.resistance (session_id, category, exercise, set_num, reps_completed, load_kg, form_ok)
                        SELECT $2, category, exercise, set_num, reps_completed, load_kg, form_ok
                        FROM jsonb_populate_record(NULL::%I.resistance, $1)', sch, sch) USING p_row, sid;
    END IF;

    RETURN 'inserted';

EXCEPTION
    WHEN check_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'sessions_effort_check'        THEN 'effort must be between 1 and 10'
            WHEN 'sessions_pain_check'          THEN 'pain must be between 0 and 10'
            WHEN 'sessions_minutes_done_check'  THEN 'minutes_done cannot be negative'
            WHEN 'sessions_prescribed_min_check' THEN 'prescribed_min cannot be negative'
            WHEN 'participants_resting_hr_check' THEN 'resting_hr must be between 30 and 120'
            WHEN 'participants_max_hr_check'    THEN 'max_hr must be between 80 and 240'
            WHEN 'participants_date_of_birth_check' THEN 'date_of_birth cannot be in the future'
            WHEN 'appointments_appt_status_check' THEN 'appt_status must be attended, missed, cancelled or scheduled'
            WHEN 'doses_doses_type_check'       THEN 'doses_type must be aerobic, resistance, mobility or stretches'
            WHEN 'doses_dose_status_check'      THEN 'dose_status must be active or superseded'
            WHEN 'resistance_set_num_check'     THEN 'set_num must be 1 or more'
            WHEN 'resistance_reps_completed_check' THEN 'reps_completed cannot be negative'
            WHEN 'resistance_load_kg_check'     THEN 'load_kg cannot be negative'
            WHEN 'resistance_form_ok_check'     THEN 'form_ok must be 0 or 1'
            WHEN 'sessions_zone_minutes_chk'    THEN 'minutes in, below and above the zone add up to more than minutes_done'
            WHEN 'participants_hr_order'        THEN 'max_hr must be higher than resting_hr'
            WHEN 'doses_intensity_order'        THEN 'intensity_low_bpm cannot be higher than intensity_high_bpm'
            WHEN 'doses_dose_version_check'     THEN 'dose_version must be 1 or more'
            ELSE 'a value is outside its allowed range (' || coalesce(cname, SQLERRM) || ')'
        END;
    WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'sessions_session_date_key' THEN 'this patient already has a session on that date'
            WHEN 'doses_one_active'          THEN 'this patient already has an active dose for that exercise'
            WHEN 'doses_version_uniq'        THEN 'that version of this dose already exists'
            WHEN 'doses_pkey'                THEN 'a dose with that dose_id already exists'
            WHEN 'participants_pkey'         THEN 'a participant with that ID already exists'
            ELSE coalesce(SQLERRM, 'duplicate value')
        END;
    WHEN foreign_key_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'doses_approved_by_staff_id_fkey' THEN 'approved_by_staff_id is not an existing staff member'
            ELSE 'a value refers to something that does not exist (' || coalesce(cname, SQLERRM) || ')'
        END;
    WHEN not_null_violation THEN
        GET STACKED DIAGNOSTICS cname = COLUMN_NAME;
        RETURN 'error: ' || coalesce(cname, 'a required column') || ' is required but empty';
    WHEN invalid_text_representation OR invalid_datetime_format OR datetime_field_overflow
         OR numeric_value_out_of_range THEN
        RETURN 'error: a value has the wrong format (' || SQLERRM || ')';
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;


-- =====================================================================
-- Add one session (plus its resistance sets) from the app's data-entry form.
--
--     SELECT public.add_session('P001',
--         '{"session_date": "2026-11-20", "equipment": "NuStep", "minutes_done": 30, "effort": 6, "pain": 0}',
--         '[{"category": "Push", "exercise": "Chest Press", "set_num": 1, "reps_completed": 12, "load_kg": 12.5, "form_ok": 1}]');
--
-- Returns 'inserted', 'sets added' or 'error: <clear message>'. It is all-or-nothing: if the
-- session or ANY set is rejected, nothing is saved. If the patient already has a session on that
-- date (for example the heart-rate monitor saved the cardio part) and sets are given, the sets
-- are ADDED to that session and the other session fields are left as they are ('sets added'). Set numbers may be left out; they are then counted per
-- exercise (1, 2, 3...) in the order given. It uses import_row, so it applies the same checks.
-- =====================================================================
CREATE OR REPLACE FUNCTION public.add_session(
    p_participant_id TEXT,
    p_session        JSONB,
    p_sets           JSONB DEFAULT '[]'::jsonb
)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    d      TEXT := NULLIF(trim(p_session ->> 'session_date'), '');
    r      TEXT;
    s      JSONB;
    i      INTEGER := 0;
    ex     TEXT;
    seen   JSONB := '{}'::jsonb;     -- exercise -> sets counted so far
    k      INTEGER;
    sch    TEXT;
    existing BOOLEAN := false;       -- true when the session was already there
BEGIN
    IF d IS NULL THEN
        RETURN 'error: session_date is required';
    END IF;
    IF p_sets IS NOT NULL AND jsonb_typeof(p_sets) <> 'array' THEN
        RETURN 'error: sets must be a list';
    END IF;

    BEGIN   -- sub-transaction: leaving it by an exception undoes everything inside
        r := public.import_row('sessions',
                 p_session || jsonb_build_object('participant_id', p_participant_id));
        IF r LIKE 'skipped%' THEN
            IF jsonb_array_length(coalesce(p_sets, '[]'::jsonb)) = 0 THEN
                RAISE EXCEPTION '%', 'error: ' || p_participant_id || ' already has a session on ' || d
                    USING ERRCODE = 'ZZ002';
            END IF;
            -- add the sets to the existing session; keep numbering after the sets already saved
            existing := true;
            SELECT schema_name INTO sch FROM public.participants WHERE participant_id = p_participant_id;
            EXECUTE format('SELECT coalesce(jsonb_object_agg(exercise, mx), ''{}''::jsonb)
                            FROM (SELECT rr.exercise, max(rr.set_num) AS mx
                                  FROM %I.resistance rr JOIN %I.sessions ss ON ss.session_id = rr.session_id
                                  WHERE ss.session_date = $1::DATE GROUP BY rr.exercise) t', sch, sch)
                INTO seen USING d;
        ELSIF r <> 'inserted' THEN
            RAISE EXCEPTION '%', r USING ERRCODE = 'ZZ002';
        END IF;

        FOR s IN SELECT value FROM jsonb_array_elements(coalesce(p_sets, '[]'::jsonb)) LOOP
            i  := i + 1;
            ex := coalesce(NULLIF(trim(s ->> 'exercise'), ''), '(no exercise)');
            IF NULLIF(trim(s ->> 'set_num'), '') IS NULL THEN
                k := coalesce((seen ->> ex)::INTEGER, 0) + 1;
                s := s || jsonb_build_object('set_num', k);
            END IF;
            seen := seen || jsonb_build_object(ex, coalesce((s ->> 'set_num')::INTEGER, 0));
            r := public.import_row('resistance',
                     s || jsonb_build_object('participant_id', p_participant_id, 'session_date', d));
            IF r <> 'inserted' THEN
                RAISE EXCEPTION '%', 'error: set ' || i || ' (' || ex || '): '
                                     || regexp_replace(r, '^(error|skipped): ?', '')
                    USING ERRCODE = 'ZZ002';
            END IF;
        END LOOP;
    EXCEPTION
        WHEN SQLSTATE 'ZZ002' THEN
            RETURN SQLERRM;
    END;

    RETURN CASE WHEN existing THEN 'sets added' ELSE 'inserted' END;
EXCEPTION
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;

-- =====================================================================
-- Appointments, for the app's Appointments tab.
--
--     SELECT public.list_appointments('P001');          -- newest first, as JSON
--     SELECT public.set_appointment_status('P001', 43, 'attended');
--
-- New appointments are scheduled with import_row('appointments', ...).
-- set_appointment_status returns 'updated' or 'error: <clear message>'.
-- =====================================================================
CREATE OR REPLACE FUNCTION public.list_appointments(p_participant_id TEXT, p_limit INTEGER DEFAULT 40)
RETURNS JSONB
LANGUAGE plpgsql
AS $fn$
DECLARE
    sch TEXT;
    res JSONB;
BEGIN
    SELECT schema_name INTO sch FROM public.participants WHERE participant_id = p_participant_id;
    IF sch IS NULL THEN
        RETURN NULL;
    END IF;
    EXECUTE format('SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.appt_datetime DESC), ''[]''::jsonb)
                    FROM (SELECT appt_id, to_char(appt_datetime, ''YYYY-MM-DD HH24:MI'') AS "when",
                                 appt_datetime, appt_type, appt_status
                          FROM %I.appointments ORDER BY appt_datetime DESC LIMIT $1) t', sch)
        INTO res USING p_limit;
    RETURN res;
END;
$fn$;


CREATE OR REPLACE FUNCTION public.set_appointment_status(
    p_participant_id TEXT, p_appt_id INTEGER, p_status TEXT)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    sch TEXT;
    n   INTEGER;
BEGIN
    SELECT schema_name INTO sch FROM public.participants WHERE participant_id = p_participant_id;
    IF sch IS NULL THEN
        RETURN 'error: participant ' || coalesce(p_participant_id, '') || ' does not exist';
    END IF;
    IF p_status IS NULL OR p_status NOT IN ('attended', 'missed', 'cancelled', 'scheduled') THEN
        RETURN 'error: status must be attended, missed, cancelled or scheduled';
    END IF;
    EXECUTE format('UPDATE %I.appointments SET appt_status = $1 WHERE appt_id = $2', sch)
        USING p_status, p_appt_id;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RETURN 'error: ' || p_participant_id || ' has no appointment number ' || coalesce(p_appt_id::TEXT, '(none)');
    END IF;
    RETURN 'updated';
EXCEPTION
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;