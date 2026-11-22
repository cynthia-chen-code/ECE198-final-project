#!/bin/bash
# Run with:  chmod +x start.sh && ./start.sh
set -e

cd "$(dirname "$0")"

echo "Starting project setup..."

# start Postgres via Homebrew
if ! brew services list | grep -q "postgresql@18.*started"; then
  brew services start postgresql@18
else
  brew services restart postgresql@18
fi
until pg_isready -q; do sleep 1; done

# rebuild the database from scratch: reset first, then schema, import functions, demo data
psql postgres -f database/setup.sql
psql mydb -f database/reset.sql
psql mydb -f database/schema.sql
psql mydb -f database/import_functions.sql
psql mydb -f database/demo_data.sql

# free the ports BEFORE starting anything (killing after start would kill the new servers)
lsof -ti :5001 | xargs kill 2>/dev/null || true
lsof -ti :8501 | xargs kill 2>/dev/null || true

export DATABASE_URL="postgresql://$(whoami)@localhost:5432/mydb"

#(skip with SKIP_SENSOR=1 ./start.sh) ---
SENSOR_DIR="sensor"    # folder that contains platformio.ini
export PATH="$PATH:$HOME/.platformio/penv/bin"

if [ "${SKIP_SENSOR:-0}" != "1" ] && [ -f "$SENSOR_DIR/platformio.ini" ] && command -v pio >/dev/null 2>&1; then
  echo "Uploading sensor code..."
  # "if !" keeps 'set -e' from killing the whole script when no board is plugged in
  if ! pio run -d "$SENSOR_DIR" -t upload; then
    echo "WARNING: sensor upload failed (is the board plugged in?). Continuing without it."
  fi
else
  echo "Skipping sensor upload."
fi

source .venv/bin/activate

# start the Flask backend in the background
flask --app src/app.py run --debug --port 5001 &
FLASK_PID=$!

# start streamlit
streamlit run src/frontend.py --server.port 8501 --server.headless true &
STREAMLIT_PID=$!

# stop both when this script exits
trap 'kill $FLASK_PID $STREAMLIT_PID 2>/dev/null' EXIT

echo "Flask:     http://127.0.0.1:5001"
echo "Streamlit: http://localhost:8501"
wait

#Both: pio device monitor -d sensor -b 115200 in new terminal