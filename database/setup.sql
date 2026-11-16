SELECT rolname FROM pg_roles;
SELECT datname FROM pg_database;

CREATE ROLE myadmin WITH LOGIN SUPERUSER; 
--CREATE ROLE myadmin WITH LOGIN SUPERUSER WITH LOGIN PASSWORD 'mypassword';
CREATE DATABASE mydb OWNER myadmin;

DROP TABLE IF EXISTS public.staff_notes, public.suggestions, public.resistance,
    public.sessions, public.doses, public.appointments, public.participants CASCADE;

\du
\l