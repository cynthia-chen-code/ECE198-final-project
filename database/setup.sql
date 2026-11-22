-- Run ONCE, connected to the built-in "postgres" database:
--     psql postgres -f database/setup.sql
CREATE ROLE myadmin WITH LOGIN SUPERUSER PASSWORD 'mypassword';
CREATE DATABASE mydb OWNER myadmin;
