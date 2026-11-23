# ECE198-final-project

## Running the project on Windows (manual setup)

Run each numbered step in its own PowerShell window, from the repo root.
Every window that needs the database needs its own `DATABASE_URL` line.

### First time only: load the database
Run these four files, in this order, against the `mydb` database
(pgAdmin's Query Tool works, or `psql` if it is on your PATH):

1. `database/reset.sql`
2. `database/schema.sql`
3. `database/import_functions.sql`
4. `database/demo_data.sql`

Warning: `reset.sql` deletes all existing data. Do not run it before a demo.

### 1. Flask (API, port 5001)
```
$env:DATABASE_URL = "postgresql://postgres:YOURPASSWORD@localhost:5432/mydb"
python src/app.py
```

### 2. Streamlit (web app, port 8501)
```
streamlit run src/frontend.py
```
Opens at http://localhost:8501. Start Flask first.

### 3. Heart-rate monitor
Find the Arduino's port with `python -m serial.tools.list_ports`, close any
serial monitor, then (one session per participant per day):
```
python tools/hr_monitor.py P0XX --port COM4 --minutes 1 --equipment treadmill
```
No Arduino? Use the simulator:
```
python tools/hr_monitor.py P0XX --simulate --minutes 4 --speed 20
```
