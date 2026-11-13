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