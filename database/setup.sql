SELECT rolname FROM pg_roles;
SELECT datname FROM pg_database;

CREATE ROLE my_admin WITH LOGIN PASSWORD 'mypassword';
CREATE DATABASE mydb OWNER my_admin;

DROP TABLE IF EXISTS public.staff_notes, public.suggestions, public.resistance,
    public.sessions, public.doses, public.appointments, public.participants CASCADE;

\du
\l