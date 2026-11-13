DROP TABLE IF EXISTS staff_notes;
DROP TABLE IF EXISTS suggestions;
DROP TABLE IF EXISTS resistance;
DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS doses;
DROP TABLE IF EXISTS appointments;
DROP TABLE IF EXISTS participants;

SELECT rolname FROM pg_roles;
SELECT datname FROM pg_database;

CREATE ROLE my_admin WITH LOGIN PASSWORD 'mypassword';
CREATE DATABASE mydb OWNER my_admin;

\du
\l

-- CREATE TABLE IF NOT EXISTS users (
--     id SERIAL PRIMARY KEY,
--     name TEXT NOT NULL,
-- );


CREATE TABLE participants (
    participant_id TEXT PRIMARY KEY, 
    full_name TEXT NOT NULL,
    age INTEGER CHECK (age BETWEEN 18 AND 120),
    diagnosis TEXT,
    limitations TEXT,
    resting_hr INTEGER CHECK (resting_hr BETWEEN 30 AND 120),
    max_hr INTEGER  CHECK (max_hr BETWEEN 80 AND 240)
);

CREATE TABLE appointments (
    appt_id SERIAL PRIMARY KEY,
    participant_id TEXT NOT NULL REFERENCES participants (participant_id),
    appt_datetime TIMESTAMP NOT NULL,
    appt_type TEXT NOT NULL,
    appt_status TEXT NOT NULL CHECK (appt_status IN ('attended', 'missed', 'cancelled', 'scheduled'))
);

CREATE TABLE doses (
    dose_id TEXT PRIMARY KEY,
    participant_id TEXT NOT NULL REFERENCES participants (participant_id),
    doses_type TEXT NOT NULL CHECK (doses_type IN ('aerobic', 'resistance', 'mobility', 'stretches')),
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
);

CREATE TABLE sessions (
    session_id SERIAL PRIMARY KEY,
    participant_id TEXT NOT NULL REFERENCES participants (participant_id),
    session_date DATE NOT NULL,
    equipment TEXT,
    minutes_done NUMERIC CHECK (minutes_done >= 0),
    prescribed_min NUMERIC CHECK (prescribed_min >= 0),
    avg_hr              NUMERIC,
    peak_hr             INTEGER,
    min_in_zone         NUMERIC,
    min_below_zone      NUMERIC,
    min_above_zone      NUMERIC,
    effort              INTEGER CHECK (effort BETWEEN 1 AND 10),
    pain                INTEGER CHECK (pain BETWEEN 0 AND 10),
    pain_location       TEXT,
    participant_request TEXT,
    UNIQUE (participant_id, session_date)
);

CREATE TABLE resistance (
    resistance_id  SERIAL PRIMARY KEY,
    session_id     INTEGER NOT NULL REFERENCES sessions (session_id),
    category       TEXT,
    exercise       TEXT,
    set_num        INTEGER CHECK (set_num >= 1),
    reps_completed INTEGER CHECK (reps_completed >= 0),
    load_kg        NUMERIC CHECK (load_kg >= 0),
    form_ok        INTEGER CHECK (form_ok IN (0, 1))
);

CREATE TABLE suggestions (
    suggestion_id   SERIAL PRIMARY KEY,
    participant_id  TEXT NOT NULL REFERENCES participants (participant_id),
    rule_name       TEXT,
    reason          TEXT,
    suggestion      TEXT,
    status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    decided_by      TEXT,
    decided_at      TIMESTAMP,
    target_dose_id  TEXT REFERENCES doses (dose_id),
    proposed_change JSONB
);

CREATE TABLE staff_notes (
    note_id SERIAL PRIMARY KEY,
    participant_id  TEXT NOT NULL REFERENCES participants (participant_id),
    appt_id        INTEGER REFERENCES appointments (appt_id),
    author         TEXT NOT NULL,
    author_role    TEXT,
    note_date      DATE NOT NULL DEFAULT CURRENT_DATE,
    note_text      TEXT NOT NULL
);




