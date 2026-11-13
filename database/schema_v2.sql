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

