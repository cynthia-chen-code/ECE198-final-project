#run chmod +x start.sh

#!/bin/bash
set -e

# Run from the script's own folder, no matter where you call it from
cd "$(dirname "$0")"

echo "Starting project setup..."

# 1. Start Postgres via Homebrew (adjust the version to match yours: brew services list)

if ! brew services list | grep -q "postgresql@18.*started"; then
  brew services start postgresql@18
else
    brew services restart postgresql@18
fi

# 2. Start Docker services (-d already detaches, so no & needed)
docker-compose up -d

# 3. Start the Flask backend in the background
export DATABASE_URL="postgresql://$(whoami)@localhost:5432/mydb"
source .venv/bin/activate
flask --app app.py run --debug --port 5001 &
FLASK_PID=$!

# Stop Flask when you Ctrl+C or the script exits
trap 'kill $FLASK_PID 2>/dev/null' EXIT

# 4. Install dependencies and run the frontend dev server (stays in foreground)
npm install
echo "Launching dev server..."
npm run dev