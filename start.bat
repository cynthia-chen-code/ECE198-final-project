REM CHECK start.sh for additional commands

@echo off
setlocal
cd /d "%~dp0"

REM --- Settings: change these to match your install ---
set PG_SERVICE=postgresql-x64-18
set PGUSER=postgres
set PGPASSWORD=your_postgres_password
set DATABASE_URL=postgresql://%PGUSER%:%PGPASSWORD%@localhost:5432/mydb
set PYTHONWARNINGS=ignore::UserWarning:multiprocessing.resource_tracker

echo Starting project setup...

REM 1. Start Postgres if it isn't accepting connections
pg_isready -q
if errorlevel 1 net start %PG_SERVICE%
:waitpg
pg_isready -q
if errorlevel 1 (
  timeout /t 1 /nobreak >nul
  goto waitpg
)

REM 2. Rebuild the database from scratch
REM    setup.sql errors with "already exists" after the first run; that's fine
psql -d postgres -f database\setup.sql
psql -v ON_ERROR_STOP=1 -d mydb -f database\reset.sql || goto :fail
psql -v ON_ERROR_STOP=1 -d mydb -f database\schema.sql || goto :fail
psql -v ON_ERROR_STOP=1 -d mydb -f database\import_functions.sql || goto :fail
psql -v ON_ERROR_STOP=1 -d mydb -f database\demo_data.sql || goto :fail

REM 3. Free the ports BEFORE starting anything
for %%P in (5001 8501) do (
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr ":%%P " ^| findstr LISTENING') do (
    taskkill /F /PID %%A >nul 2>&1
  )
)

REM 4. Start Flask and Streamlit, each in its own window
start "Flask" cmd /k ".venv\Scripts\python.exe -m flask --app src/app.py run --debug --port 5001"
start "Streamlit" cmd /k ".venv\Scripts\python.exe -m streamlit run src/frontend.py --server.port 8501 --server.headless true"

echo.
echo Flask:     http://127.0.0.1:5001
echo Streamlit: http://localhost:8501
echo Close the two server windows to stop them.
goto :eof

:fail
echo.
echo A database step failed. Read the error above.
pause
exit /b 1