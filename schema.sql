CREATE TABLE IF NOT EXISTS people (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    score DOUBLE PRECISION
);

INSERT INTO people (name, score) VALUES
  ('Alice', 91.5), ('Bob', 78.0), ('Cara', 84.2);