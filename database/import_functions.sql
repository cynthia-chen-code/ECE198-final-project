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


-- =====================================================================
-- STAFF
--     SELECT public.add_staff('{"first_name": "Sam", "last_name": "Lee", "role": "kinesiologist", "email": "sam@example.com"}');
--     SELECT public.list_staff();                  -- all staff as JSON (list_staff(true) = active only)
--     SELECT public.set_staff_active(5, false);    -- deactivate (staff are never deleted: old records point to them)
-- =====================================================================
CREATE OR REPLACE FUNCTION public.add_staff(p_row JSONB)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    cname TEXT;
BEGIN
    IF NULLIF(trim(p_row ->> 'first_name'), '') IS NULL OR NULLIF(trim(p_row ->> 'last_name'), '') IS NULL THEN
        RETURN 'error: first name and last name are required';
    END IF;
    INSERT INTO public.staff (first_name, last_name, role, email, phone)
    VALUES (trim(p_row ->> 'first_name'), trim(p_row ->> 'last_name'),
            NULLIF(trim(p_row ->> 'role'), ''), NULLIF(trim(p_row ->> 'email'), ''),
            NULLIF(trim(p_row ->> 'phone'), ''));
    RETURN 'inserted';
EXCEPTION
    WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'staff_email_uniq'     THEN 'a staff member with that email already exists'
            WHEN 'staff_name_role_uniq' THEN 'a staff member with that name and role already exists'
            ELSE 'that staff member already exists'
        END;
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;


CREATE OR REPLACE FUNCTION public.list_staff(p_active_only BOOLEAN DEFAULT FALSE)
RETURNS JSONB
LANGUAGE sql
AS $fn$
    SELECT coalesce(jsonb_agg(jsonb_build_object(
               'staff_id', staff_id, 'name', first_name || ' ' || last_name, 'role', role,
               'email', email, 'phone', phone, 'is_active', is_active)
               ORDER BY last_name, first_name), '[]'::jsonb)
    FROM public.staff
    WHERE NOT p_active_only OR is_active;
$fn$;


CREATE OR REPLACE FUNCTION public.set_staff_active(p_staff_id INTEGER, p_active BOOLEAN)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    n INTEGER;
BEGIN
    UPDATE public.staff SET is_active = p_active WHERE staff_id = p_staff_id;
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n = 0 THEN
        RETURN 'error: no staff member with id ' || coalesce(p_staff_id::TEXT, '(none)');
    END IF;
    RETURN 'updated';
END;
$fn$;


-- =====================================================================
-- DOSES (the prescription)
--
--     SELECT public.list_doses('P001');          -- the active doses as JSON  (list_doses('P001', true) = with history)
--     SELECT public.set_dose('P001', '{"doses_type": "resistance", "category": "Push", "exercise": "Chest Press",
--                                      "load_kg": 12, "approved_by_staff_id": 3}');
--
-- set_dose never edits a dose in place. If the patient already has an ACTIVE dose for that
-- type + category + exercise, the old one becomes 'superseded' and a new version (version + 1) is
-- created with the values you pass; values you leave out are copied from the old version.
-- If there is no active dose yet, a new one (version 1, or next free version) is created.
-- Returns 'created', 'updated (version N)' or 'error: <clear message>'. Nothing is saved on error.
-- =====================================================================
CREATE SEQUENCE IF NOT EXISTS public.dose_id_seq;

CREATE OR REPLACE FUNCTION public.list_doses(p_participant_id TEXT, p_history BOOLEAN DEFAULT FALSE)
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
    EXECUTE format('SELECT coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.doses_type, t.exercise, t.dose_version DESC), ''[]''::jsonb)
                    FROM (SELECT d.dose_id, d.doses_type, d.category, d.exercise, d.dose_version, d.dose_status,
                                 d.created_date::TEXT AS created_date, d.duration_min, d.intensity_low_bpm,
                                 d.intensity_high_bpm, d.load_kg, d.dose_sets, d.reps,
                                 s.first_name || '' '' || s.last_name AS approved_by
                          FROM %I.doses d LEFT JOIN public.staff s ON s.staff_id = d.approved_by_staff_id
                          WHERE $1 OR d.dose_status = ''active'') t', sch)
        INTO res USING coalesce(p_history, false);
    RETURN res;
END;
$fn$;


CREATE OR REPLACE FUNCTION public.set_dose(p_participant_id TEXT, p_dose JSONB)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    sch   TEXT;
    t     TEXT := NULLIF(trim(p_dose ->> 'doses_type'), '');
    cat   TEXT := NULLIF(trim(p_dose ->> 'category'), '');
    ex    TEXT := NULLIF(trim(p_dose ->> 'exercise'), '');
    old   RECORD;
    found_old BOOLEAN;
    ver   INTEGER;
    newid TEXT;
    cname TEXT;
    v_dur NUMERIC; v_lo INTEGER; v_hi INTEGER; v_load NUMERIC; v_sets INTEGER; v_reps INTEGER;
BEGIN
    SELECT schema_name INTO sch FROM public.participants WHERE participant_id = p_participant_id;
    IF sch IS NULL THEN
        RETURN 'error: participant ' || coalesce(p_participant_id, '') || ' does not exist';
    END IF;
    IF t IS NULL OR t NOT IN ('aerobic', 'resistance', 'mobility', 'stretches') THEN
        RETURN 'error: doses_type must be aerobic, resistance, mobility or stretches';
    END IF;
    IF ex IS NULL AND t <> 'aerobic' THEN
        RETURN 'error: exercise is required';
    END IF;

    EXECUTE format('SELECT dose_id, dose_version, duration_min, intensity_low_bpm, intensity_high_bpm,
                           load_kg, dose_sets, reps
                    FROM %I.doses
                    WHERE dose_status = ''active'' AND doses_type = $1
                      AND coalesce(category, '''') = coalesce($2, '''')
                      AND coalesce(exercise, '''') = coalesce($3, '''')', sch)
        INTO old USING t, cat, ex;
    found_old := old.dose_id IS NOT NULL;      -- (EXECUTE does not set FOUND)

    -- values: what was passed, otherwise copied from the old version
    v_dur  := CASE WHEN p_dose ? 'duration_min'       THEN NULLIF(p_dose ->> 'duration_min', '')::NUMERIC   WHEN found_old THEN old.duration_min END;
    v_lo   := CASE WHEN p_dose ? 'intensity_low_bpm'  THEN NULLIF(p_dose ->> 'intensity_low_bpm', '')::INTEGER  WHEN found_old THEN old.intensity_low_bpm END;
    v_hi   := CASE WHEN p_dose ? 'intensity_high_bpm' THEN NULLIF(p_dose ->> 'intensity_high_bpm', '')::INTEGER WHEN found_old THEN old.intensity_high_bpm END;
    v_load := CASE WHEN p_dose ? 'load_kg'            THEN NULLIF(p_dose ->> 'load_kg', '')::NUMERIC        WHEN found_old THEN old.load_kg END;
    v_sets := CASE WHEN p_dose ? 'dose_sets'          THEN NULLIF(p_dose ->> 'dose_sets', '')::INTEGER      WHEN found_old THEN old.dose_sets END;
    v_reps := CASE WHEN p_dose ? 'reps'               THEN NULLIF(p_dose ->> 'reps', '')::INTEGER           WHEN found_old THEN old.reps END;

    EXECUTE format('SELECT coalesce(max(dose_version), 0) + 1 FROM %I.doses
                    WHERE doses_type = $1 AND coalesce(category, '''') = coalesce($2, '''')
                      AND coalesce(exercise, '''') = coalesce($3, '''')', sch)
        INTO ver USING t, cat, ex;

    IF found_old THEN
        newid := regexp_replace(old.dose_id, '-v[0-9]+$', '') || '-v' || ver;
        EXECUTE format('UPDATE %I.doses SET dose_status = ''superseded'' WHERE dose_id = $1', sch) USING old.dose_id;
    ELSE
        newid := p_participant_id || '-' || upper(left(t, 3)) || '-' || nextval('public.dose_id_seq');
    END IF;

    EXECUTE format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_version, dose_status,
                                          created_date, approved_by_staff_id, duration_min, intensity_low_bpm,
                                          intensity_high_bpm, load_kg, dose_sets, reps)
                    VALUES ($1, $2, $3, $4, $5, ''active'', CURRENT_DATE, $6, $7, $8, $9, $10, $11, $12)', sch)
        USING newid, t, cat, ex, ver, NULLIF(p_dose ->> 'approved_by_staff_id', '')::INTEGER,
              v_dur, v_lo, v_hi, v_load, v_sets, v_reps;

    RETURN CASE WHEN found_old THEN 'updated (version ' || ver || ')' ELSE 'created' END;

EXCEPTION
    WHEN check_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'doses_intensity_order'        THEN 'the low heart rate cannot be higher than the high heart rate'
            WHEN 'doses_duration_min_check'     THEN 'duration must be more than 0 minutes'
            WHEN 'doses_intensity_low_bpm_check'  THEN 'low heart rate must be more than 0'
            WHEN 'doses_intensity_high_bpm_check' THEN 'high heart rate must be more than 0'
            ELSE 'a value is outside its allowed range (' || coalesce(cname, SQLERRM) || ')'
        END;
    WHEN unique_violation THEN
        GET STACKED DIAGNOSTICS cname = CONSTRAINT_NAME;
        RETURN 'error: ' || CASE cname
            WHEN 'doses_one_active'   THEN 'this patient already has an active dose for that exercise'
            WHEN 'doses_version_uniq' THEN 'that version of this dose already exists'
            ELSE 'that dose id is already used (' || coalesce(cname, SQLERRM) || ')'
        END;
    WHEN foreign_key_violation THEN
        RETURN 'error: approved_by_staff_id is not an existing staff member';
    WHEN invalid_text_representation OR numeric_value_out_of_range THEN
        RETURN 'error: a value has the wrong format (' || SQLERRM || ')';
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;


-- =====================================================================
-- Approve or reject a rule suggestion, and APPLY it when approved.
--
--     SELECT public.decide_suggestion('P001', 12, 'approved', 3);   -- staff_id 3 approves
--
-- Approved suggestions that propose a change really change the prescription, using set_dose
-- (the old dose is kept as 'superseded'): intensity / duration / load changes, and exercise
-- swaps from the new-exercises rule. Safety, request and missed-session flags change nothing.
-- All or nothing: if the change cannot be applied, the suggestion stays pending.
-- Returns 'rejected', 'approved', 'approved (prescription updated)' or 'error: <message>'.
-- =====================================================================
CREATE OR REPLACE FUNCTION public.decide_suggestion(
    p_participant_id TEXT, p_suggestion_id INTEGER, p_decision TEXT, p_staff_id INTEGER DEFAULT NULL)
RETURNS TEXT
LANGUAGE plpgsql
AS $fn$
DECLARE
    sch     TEXT;
    stat    TEXT;
    target  TEXT;
    change  JSONB;
    dose    RECORD;
    base    JSONB;
    k       TEXT;
    v       JSONB;
    swap    JSONB;
    res     TEXT;
    applied BOOLEAN := false;
BEGIN
    SELECT schema_name INTO sch FROM public.participants WHERE participant_id = p_participant_id;
    IF sch IS NULL THEN
        RETURN 'error: participant ' || coalesce(p_participant_id, '') || ' does not exist';
    END IF;
    IF p_decision IS NULL OR p_decision NOT IN ('approved', 'rejected') THEN
        RETURN 'error: decision must be approved or rejected';
    END IF;

    EXECUTE format('SELECT status, target_dose_id, proposed_change FROM %I.suggestions
                    WHERE suggestion_id = $1 FOR UPDATE', sch)
        INTO stat, target, change USING p_suggestion_id;
    IF stat IS NULL THEN                         -- (EXECUTE does not set FOUND)
        RETURN 'error: suggestion ' || coalesce(p_suggestion_id::TEXT, '') || ' not found';
    END IF;
    IF stat <> 'pending' THEN
        RETURN 'error: this suggestion was already ' || stat;
    END IF;

    IF p_decision = 'approved' AND change IS NOT NULL AND jsonb_typeof(change) = 'object' THEN
        IF change ? 'swaps' THEN
            FOR swap IN SELECT value FROM jsonb_array_elements(change -> 'swaps') LOOP
                EXECUTE format('SELECT doses_type, category, dose_sets, reps FROM %I.doses
                                WHERE dose_id = $1 AND dose_status = ''active''', sch)
                    INTO dose USING swap ->> 'dose_id';
                IF dose.doses_type IS NULL THEN
                    RAISE EXCEPTION '%', 'the dose ' || (swap ->> 'dose_id') || ' has changed since this suggestion was made; reject it and run the rules again' USING ERRCODE = 'ZZ003';
                END IF;
                EXECUTE format('UPDATE %I.doses SET dose_status = ''superseded'' WHERE dose_id = $1', sch)
                    USING swap ->> 'dose_id';
                res := public.set_dose(p_participant_id, jsonb_build_object(
                           'doses_type', dose.doses_type, 'category', dose.category,
                           'exercise', swap ->> 'to_exercise', 'load_kg', swap -> 'to_load_kg',
                           'dose_sets', dose.dose_sets, 'reps', dose.reps,
                           'approved_by_staff_id', p_staff_id));
                IF res LIKE 'error:%' THEN
                    RAISE EXCEPTION '%', substr(res, 8) USING ERRCODE = 'ZZ003';
                END IF;
                applied := true;
            END LOOP;
        ELSIF target IS NOT NULL THEN
            EXECUTE format('SELECT doses_type, category, exercise FROM %I.doses
                            WHERE dose_id = $1 AND dose_status = ''active''', sch)
                INTO dose USING target;
            IF dose.doses_type IS NULL THEN
                RAISE EXCEPTION '%', 'the dose ' || target || ' has changed since this suggestion was made; reject it and run the rules again' USING ERRCODE = 'ZZ003';
            END IF;
            base := jsonb_build_object('doses_type', dose.doses_type, 'category', dose.category,
                                       'exercise', dose.exercise, 'approved_by_staff_id', p_staff_id);
            FOR k, v IN SELECT key, value FROM jsonb_each(change) LOOP
                IF jsonb_typeof(v) = 'object' AND v ? 'to' THEN
                    base := base || jsonb_build_object(k, v -> 'to');
                END IF;
            END LOOP;
            res := public.set_dose(p_participant_id, base);
            IF res LIKE 'error:%' THEN
                RAISE EXCEPTION '%', substr(res, 8) USING ERRCODE = 'ZZ003';
            END IF;
            applied := true;
        END IF;
    END IF;

    EXECUTE format('UPDATE %I.suggestions SET status = $1, decided_by_staff_id = $2, decided_at = now()
                    WHERE suggestion_id = $3', sch)
        USING p_decision, p_staff_id, p_suggestion_id;

    RETURN CASE WHEN applied THEN 'approved (prescription updated)' ELSE p_decision END;

EXCEPTION
    WHEN SQLSTATE 'ZZ003' THEN
        RETURN 'error: ' || SQLERRM;
    WHEN foreign_key_violation THEN
        RETURN 'error: the staff member does not exist';
    WHEN OTHERS THEN
        RETURN 'error: ' || SQLERRM;
END;
$fn$;