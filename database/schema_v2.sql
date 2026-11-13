DROP TABLE IF EXISTS participants;
DROP TABLE IF EXISTS appointments;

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
    participant_id TEXT NOT NULL REFERENCES participants(participant_id),
    appt_datetime TIMESTAMP NOT NULL,
    appt_type TEXT NOT NULL,
    appt_status TEXT NOT NULL CHECK (appt_status IN ('attended', 'missed', 'cancelled', 'scheduled'))
);



