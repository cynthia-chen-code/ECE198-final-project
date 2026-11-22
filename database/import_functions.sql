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
            ELSE 'a value is outside its allowed range (' || coalesce(cname, SQLERRM) || ')'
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
