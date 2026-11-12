SELECT rolname FROM pg_roles WHERE rolname = 'my_admin';
SELECT datname FROM pg_database WHERE datname = 'mydb';

CREATE ROLE my_admin WITH LOGIN PASSWORD 'mypassword';
CREATE DATABASE mydb OWNER my_admin;


CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    score DOUBLE PRECISION
);

CREATE TABLE push (
    push_id        SERIAL PRIMARY KEY,
    exercise_name  VARCHAR,
    reps           INTEGER DEFAULT 0,
    target_reps    INTEGER,
    weight_lbs     DOUBLE PRECISION
);

CREATE TABLE sessions (
    session_id      SERIAL PRIMARY KEY,
    date            DATE,
    is_active       BOOLEAN DEFAULT FALSE,
    is_scheduled    BOOLEAN DEFAULT TRUE,
    patient_id      INTEGER REFERENCES patient_list (patient_id),
    cardio_id       INTEGER REFERENCES cardio (cardio_id),
    mobility_id     INTEGER REFERENCES mobility (mobility_id),
    squat_lunge_id  INTEGER REFERENCES squat_lunge (squat_lunge_id),
    push_id         INTEGER REFERENCES push (push_id),
    pull_id         INTEGER REFERENCES pull (pull_id),
    hinge_id        INTEGER REFERENCES hinge (hinge_id),
    carry_id        INTEGER REFERENCES carry (carry_id),
    core_id         INTEGER REFERENCES core (core_id),
    stretch_id      INTEGER REFERENCES stretch (stretch_id),
    heart_rate_id   INTEGER REFERENCES heart_rate (heart_rate_id)
);