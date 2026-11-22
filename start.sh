#run chmod +x start.sh

#!/bin/bash
set -e

cd "$(dirname "$0")"

echo "Starting project setup..."

# start Postgres via Homebrew
if ! brew services list | grep -q "postgresql@18.*started"; then
  brew services start postgresql@18
else
    brew services restart postgresql@18
    until pg_isready -q; do sleep 1; done
fi

# start the Flask backend in the background
export DATABASE_URL="postgresql://$(whoami)@localhost:5432/mydb"
source .venv/bin/activate

flask --app app.py run --debug --port 5001 &
FLASK_PID=$!

# steamlit
streamlit run frontend.py --server.port 8501 --server.headless true &
STREAMLIT_PID=$!

lsof -ti :5001 | xargs kill 2>/dev/null || true
lsof -ti :8501 | xargs kill 2>/dev/null || true

# stop both
trap 'kill $FLASK_PID $STREAMLIT_PID 2>/dev/null' EXIT

# install dependencies and run the frontend dev server 
echo "Flask:     http://127.0.0.1:5001"
echo "Streamlit: http://localhost:8501"
wait