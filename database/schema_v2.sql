DROP TABLE IF EXISTS sessions;
DROP TABLE IF EXISTS doses;
DROP TABLE IF EXISTS appointments;
DROP TABLE IF EXISTS participants;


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

