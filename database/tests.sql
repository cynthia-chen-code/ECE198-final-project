-- CCCARE database integrity tests.
-- Run AFTER schema.sql, import_functions.sql and demo_data.sql.
-- Written for the revised schema.sql (patient tables have no participant_id column;
-- the schema itself identifies the patient).
-- Each test tries to put BAD data into the database and checks that it is rejected.
-- Nothing is ever saved: every statement is rolled back, whether it is accepted or not.
-- Expected result: every row says PASS.

CREATE OR REPLACE FUNCTION public.run_integrity_tests()
RETURNS TABLE (test_no INTEGER, test TEXT, expected TEXT, result TEXT, detail TEXT)
LANGUAGE plpgsql
AS $fn$
DECLARE
    s1 TEXT;                 -- schema of patient P001
    s2 TEXT;                 -- schema of patient P002
    t RECORD;
    accepted BOOLEAN;
    n INTEGER := 0;
BEGIN
    SELECT schema_name INTO s1 FROM public.participants WHERE participant_id = 'P001';
    SELECT schema_name INTO s2 FROM public.participants WHERE participant_id = 'P002';
    IF s1 IS NULL OR s2 IS NULL THEN
        RAISE EXCEPTION 'Load demo_data.sql first (patients P001 and P002 are needed).';
    END IF;

    FOR t IN
        SELECT * FROM (VALUES
          -- label, expected, statement
          ('Participant born in the future', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name, date_of_birth) VALUES (''T1'', ''A'', ''B'', CURRENT_DATE + 1)'),
          ('Resting heart rate of 10 (minimum 30)', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name, resting_hr) VALUES (''T2'', ''A'', ''B'', 10)'),
          ('Max heart rate of 300 (maximum 240)', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name, max_hr) VALUES (''T3'', ''A'', ''B'', 300)'),
          ('Duplicate participant ID (P001 again)', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name) VALUES (''P001'', ''A'', ''B'')'),
          ('Max heart rate not above resting heart rate', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name, resting_hr, max_hr) VALUES (''T6'', ''A'', ''B'', 100, 90)'),
          ('Participant with no first name', 'reject',
           'INSERT INTO public.participants (participant_id, first_name, last_name) VALUES (''T5'', NULL, ''B'')'),

          ('Two staff members with the same email', 'reject',
           'INSERT INTO public.staff (first_name, last_name, role, email) VALUES (''A'', ''B'', ''physio'', ''same@example.com''), (''C'', ''D'', ''physio'', ''SAME@example.com'')'),
          ('Appointment with an invalid status', 'reject',
           format('INSERT INTO %I.appointments (appt_datetime, appt_type, appt_status) VALUES (now(), ''aerobic'', ''maybe'')', s1)),
          ('Appointment with no date', 'reject',
           format('INSERT INTO %I.appointments (appt_datetime, appt_type, appt_status) VALUES (NULL, ''aerobic'', ''scheduled'')', s1)),

          ('Dose with an invalid type', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, dose_status) VALUES (''X1'', ''swimming'', ''active'')', s1)),
          ('Dose lasting 0 minutes', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, dose_status, duration_min) VALUES (''X2'', ''aerobic'', ''active'', 0)', s1)),
          ('Dose approved by a staff member who does not exist', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, dose_status, approved_by_staff_id) VALUES (''X3'', ''aerobic'', ''active'', 99999)', s1)),
          ('Dose with version 0 (starts at 1)', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_status, dose_version) VALUES (''X6'', ''mobility'', ''Test'', ''Move'', ''active'', 0)', s1)),
          ('Dose whose lower heart rate is above its upper heart rate', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_status, intensity_low_bpm, intensity_high_bpm) VALUES (''X7'', ''mobility'', ''Test'', ''Move'', ''active'', 140, 110)', s1)),
          ('Second active dose for the same exercise', 'reject',
           format('INSERT INTO %1$I.doses (dose_id, doses_type, category, exercise, dose_status) SELECT dose_id || ''-COPY'', doses_type, category, exercise, ''active'' FROM %1$I.doses WHERE dose_status = ''active'' LIMIT 1', s1)),
          ('Same dose version recorded twice', 'reject',
           format('INSERT INTO %1$I.doses (dose_id, doses_type, category, exercise, dose_status, dose_version) SELECT dose_id || ''-DUP'', doses_type, category, exercise, ''superseded'', dose_version FROM %1$I.doses LIMIT 1', s1)),
          ('Dose ID already used by another patient', 'reject',
           format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_status) SELECT dose_id, ''mobility'', ''Test'', ''Move'', ''superseded'' FROM %I.doses LIMIT 1', s2, s1)),
          ('Duplicate dose ID', 'reject',
           format('INSERT INTO %1$I.doses (dose_id, doses_type, dose_status) SELECT dose_id, ''aerobic'', ''active'' FROM %1$I.doses LIMIT 1', s1)),

          ('Session with effort 11 (scale is 1 to 10)', 'reject',
           format('INSERT INTO %I.sessions (session_date, effort) VALUES (DATE ''2099-01-01'', 11)', s1)),
          ('Session with effort 0 (scale is 1 to 10)', 'reject',
           format('INSERT INTO %I.sessions (session_date, effort) VALUES (DATE ''2099-01-01'', 0)', s1)),
          ('Session with pain 11 (scale is 0 to 10)', 'reject',
           format('INSERT INTO %I.sessions (session_date, pain) VALUES (DATE ''2099-01-01'', 11)', s1)),
          ('Session with negative minutes done', 'reject',
           format('INSERT INTO %I.sessions (session_date, minutes_done) VALUES (DATE ''2099-01-01'', -5)', s1)),
          ('Session with no date', 'reject',
           format('INSERT INTO %I.sessions (session_date, effort) VALUES (NULL, 5)', s1)),
          ('Session with more zone minutes than minutes done', 'reject',
           format('INSERT INTO %I.sessions (session_date, minutes_done, min_in_zone, min_below_zone, min_above_zone) VALUES (DATE ''2099-01-01'', 20, 15, 10, 5)', s1)),
          ('Second session on the same day', 'reject',
           format('INSERT INTO %1$I.sessions (session_date) SELECT session_date FROM %1$I.sessions LIMIT 1', s1)),

          ('Resistance set number 0 (starts at 1)', 'reject',
           format('INSERT INTO %1$I.resistance (session_id, set_num) SELECT session_id, 0 FROM %1$I.sessions LIMIT 1', s1)),
          ('Resistance form flag of 2 (must be 0 or 1)', 'reject',
           format('INSERT INTO %1$I.resistance (session_id, form_ok) SELECT session_id, 2 FROM %1$I.sessions LIMIT 1', s1)),
          ('Resistance with negative load', 'reject',
           format('INSERT INTO %1$I.resistance (session_id, load_kg) SELECT session_id, -5 FROM %1$I.sessions LIMIT 1', s1)),
          ('Resistance row for a session that does not exist', 'reject',
           format('INSERT INTO %I.resistance (session_id, set_num) VALUES (999999, 1)', s1)),

          ('Suggestion with an invalid status', 'reject',
           format('INSERT INTO %I.suggestions (rule_name, status) VALUES (''test'', ''maybe'')', s1)),
          ('Suggestion aimed at a dose that does not exist', 'reject',
           format('INSERT INTO %I.suggestions (rule_name, target_dose_id) VALUES (''test'', ''NO-SUCH-DOSE'')', s1)),

          ('Staff note with no author', 'reject',
           format('INSERT INTO %I.staff_notes (author_staff_id, note_text) VALUES (NULL, ''hello'')', s1)),
          ('Staff note by a staff member who does not exist', 'reject',
           format('INSERT INTO %I.staff_notes (author_staff_id, note_text) VALUES (99999, ''hello'')', s1)),
          ('Assessment with top blood pressure below the bottom number', 'reject',
           format('INSERT INTO %I.assessments (assessment_date, systolic_bp, diastolic_bp) VALUES (CURRENT_DATE, 70, 120)', s1)),

          -- Good data must still be accepted (otherwise the rules above would be useless).
          ('A normal session is accepted', 'accept',
           format('INSERT INTO %I.sessions (session_date, effort, pain, minutes_done) VALUES (DATE ''2099-01-01'', 6, 0, 30)', s1)),
          ('A normal dose is accepted', 'accept',
           format('INSERT INTO %I.doses (dose_id, doses_type, category, exercise, dose_status, duration_min, intensity_low_bpm, intensity_high_bpm) VALUES (''OK1'', ''mobility'', ''Test'', ''Move'', ''active'', 25, 100, 120)', s2))
        ) AS v(label, expected, stmt)
    LOOP
        n := n + 1;
        accepted := FALSE;
        BEGIN
            EXECUTE t.stmt;
            accepted := TRUE;
            RAISE EXCEPTION 'rollback' USING ERRCODE = 'ZZ001';   -- undo it either way
        EXCEPTION
            WHEN SQLSTATE 'ZZ001' THEN
                NULL;                                             -- statement was accepted
            WHEN OTHERS THEN
                test_no := n; test := t.label; expected := t.expected;
                IF t.expected = 'reject' THEN result := 'PASS'; ELSE result := 'FAIL'; END IF;
                detail := left(SQLERRM, 110);
                RETURN NEXT;
                CONTINUE;
        END;
        test_no := n; test := t.label; expected := t.expected;
        IF t.expected = 'accept' THEN result := 'PASS'; detail := 'accepted (and rolled back)';
        ELSE result := 'FAIL'; detail := 'this bad data was ACCEPTED'; END IF;
        RETURN NEXT;
    END LOOP;
END;
$fn$;

SELECT * FROM public.run_integrity_tests();
