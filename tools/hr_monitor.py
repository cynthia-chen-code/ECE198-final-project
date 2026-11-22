"""Heart-rate monitor -> CCCare session.

# ===== DEMO COMMANDS (run from the repo root, with Flask running) =====
# If "python" isn't found, use "py" instead.
#
# 1. REAL Arduino (finger on the sensor; close the Arduino Serial Monitor first; use your own COM port)
#    python tools/hr_monitor.py P003 --port COM3 --minutes 1
#
# 2. BACKUP if the Arduino doesn't work (fake heart rate, finishes in about 12 seconds)
#    python tools/hr_monitor.py P003 --simulate --minutes 4 --speed 20
#
# 3. ALERTS demo (acts out a heart rate climbing past the maximum; --dry-run means nothing is saved)
#    python tools/hr_monitor.py P003 --simulate --minutes 5 --speed 15 --scenario high --dry-run
#
# Press Enter at the effort and pain questions.
# Only one session per participant per day can be saved. For a second run on the same person, use another ID
# (P004, P005, ...) or add --dry-run.


Reads the Arduino (heart_rate_monitor.ino, one line per second: millis,bpm,quality),
works out how long the participant spent below / in / above their target zone,
and saves the finished cardio session through the Flask API.

Target zone = 40-60% of heart-rate reserve:  resting + 0.4 * (max - resting)  to  resting + 0.6 * (max - resting)

Examples
    python tools/hr_monitor.py P003 --port COM3 --minutes 20
    python tools/hr_monitor.py P003 --simulate --minutes 20 --speed 30     (no hardware, runs 30x faster)
    python tools/hr_monitor.py P003 --simulate --speed 60 --dry-run        (print result, don't save)

Alerts: while it runs, the terminal beeps and prints an ALERT line when the heart rate
  - is at or above the participant's maximum for 3 seconds in a row (STOP),
  - stays ABOVE the target zone for 10 seconds in a row (slow down),
  - stays BELOW the zone for 10 seconds in a row after the 3-minute warm-up (speed up),
  - or there is no signal for 15 seconds (check the finger on the sensor).
An alert repeats every 30 seconds while the problem continues. The times are options (see --help).
These are prototype thresholds: a clinician should set the real ones.

Login: if the app has a login, the script asks for the username and password. Type the username and password when asked, or set the
environment variables CCCARE_USER and CCCARE_PASSWORD first (handy for repeated runs).

Needs:  pip install pyserial requests     (pyserial is only needed with a real device)
"""
import argparse
import getpass
import os
import random
import sys
import time
from datetime import date

import requests

API_URL = "http://127.0.0.1:5001"
EQUIPMENT = ["treadmill", "recumbent bike", "elliptical"]


def login(api, user=None):
    """Log in once and return the headers every later request needs.
    If the app has no login (no /api/login), nothing is needed and the headers are empty."""
    try:
        probe = requests.post(f"{api}/api/login", json={}, timeout=15)
    except requests.exceptions.RequestException as e:
        sys.exit(f"Could not reach the server at {api}: {e}")
    if probe.status_code == 404:
        return {}
    user = user or os.environ.get("CCCARE_USER") or input("CCCare username: ").strip()
    password = os.environ.get("CCCARE_PASSWORD") or getpass.getpass("Password: ")
    try:
        r = requests.post(f"{api}/api/login", json={"username": user, "password": password}, timeout=15)
    except requests.exceptions.RequestException as e:
        sys.exit(f"Could not reach the server at {api}: {e}")
    if not r.ok:
        try:
            msg = r.json().get("error", r.status_code)
        except ValueError:
            msg = f"HTTP {r.status_code}"
        sys.exit(f"Login failed: {msg}")
    return {"Authorization": f"Bearer {r.json()['token']}"}


def get_participant(api, pid, headers):
    r = requests.get(f"{api}/api/participants/{pid}", headers=headers, timeout=15)
    if r.status_code == 404:
        sys.exit(f"Participant {pid} not found.")
    r.raise_for_status()
    p = r.json()["participant"]
    if not p.get("resting_hr") or not p.get("max_hr"):
        sys.exit(f"{pid} has no resting/max heart rate on file, so no zone can be computed.")
    return p


def zone_bounds(resting, maxhr):
    reserve = maxhr - resting
    return resting + 0.4 * reserve, resting + 0.6 * reserve


def real_readings(port, baud=115200):
    """Yield (bpm, quality) once per line from the Arduino."""
    try:
        import serial
    except ImportError:
        sys.exit("pyserial is not installed. Run:  pip install pyserial")
    with serial.Serial(port, baud, timeout=3) as ser:
        ser.reset_input_buffer()
        while True:
            line = ser.readline().decode("ascii", errors="ignore").strip()
            parts = line.split(",")
            if len(parts) != 3:
                continue                      # blank line, 'Sensor not found', partial line
            try:
                yield int(parts[1]), int(parts[2])
            except ValueError:
                continue


def fake_readings(resting, low, high, speed, maxhr=None, scenario="normal"):
    """Pretend participant: 5 s with no signal, warm-up ramp, then wandering around the zone.
    scenario: normal | high (climbs past the maximum) | low (stays under the zone) | dropout (signal lost)."""
    for _ in range(5):
        time.sleep(1 / speed)
        yield 0, 0
    bpm = resting + 8.0
    t = 0
    target = (low + high) / 2
    while True:
        time.sleep(1 / speed)
        t += 1
        goal = target + random.choice([-3, 0, 0, 3]) if t > 120 else resting + 8 + t * (target - resting - 8) / 120
        if scenario == "high" and t > 150:
            goal = (maxhr or high) + 4
        elif scenario == "low":
            goal = resting + 6
        elif scenario == "dropout" and 150 < t <= 185:
            yield 0, 0
            continue
        bpm += (goal - bpm) * 0.15 + random.uniform(-1.5, 1.5)
        q = 0 if random.random() < 0.02 else 1          # occasional dropped reading
        yield (int(round(bpm)) if q else 0), q


def ask_int(prompt, lo, hi, default):
    while True:
        raw = input(f"{prompt} [{default}]: ").strip()
        if raw == "":
            return default
        if raw.isdigit() and lo <= int(raw) <= hi:
            return int(raw)
        print(f"  enter a whole number from {lo} to {hi}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("participant_id")
    ap.add_argument("--port", help="serial port of the Arduino, e.g. COM3")
    ap.add_argument("--simulate", action="store_true", help="no hardware: use fake heart-rate data")
    ap.add_argument("--speed", type=float, default=1.0, help="simulation speed multiplier (default 1)")
    ap.add_argument("--minutes", type=float, default=20, help="cardio length to run (default 20, CCCARE uses 15-30)")
    ap.add_argument("--equipment", choices=EQUIPMENT, default=EQUIPMENT[0])
    ap.add_argument("--api", default=API_URL)
    ap.add_argument("--user", help="CCCare username (or set CCCARE_USER)")
    ap.add_argument("--dry-run", action="store_true", help="show the result but do not save it")
    ap.add_argument("--scenario", choices=["normal", "high", "low", "dropout"], default="normal",
                    help="with --simulate: act out a problem so you can see the alerts")
    ap.add_argument("--alert-seconds", type=int, default=10, help="seconds above/below the zone before an alert (default 10)")
    ap.add_argument("--warmup-min", type=float, default=3, help="no 'below zone' alerts during this warm-up (default 3 min)")
    ap.add_argument("--no-beep", action="store_true", help="print alerts without the terminal beep")
    a = ap.parse_args()

    if not a.simulate and not a.port:
        sys.exit("Give --port COM3 (your Arduino's port) or use --simulate.")

    headers = login(a.api, a.user)
    p = get_participant(a.api, a.participant_id, headers)
    low, high = zone_bounds(p["resting_hr"], p["max_hr"])
    print(f"{p['full_name']} ({a.participant_id}): resting {p['resting_hr']}, max {p['max_hr']}")
    print(f"Target zone {low:.0f}-{high:.0f} bpm. Running {a.minutes:g} minutes. Ctrl+C to stop early.\n")

    source = (fake_readings(p["resting_hr"], low, high, a.speed, p["max_hr"], a.scenario) if a.simulate
              else real_readings(a.port))
    total_s = int(round(a.minutes * 60))
    secs = below = inz = above = 0
    valid = []
    maxhr = p["max_hr"]
    run = {"stop": 0, "above": 0, "below": 0, "nosignal": 0}     # seconds in a row for each problem
    last_alert = {}                                               # problem -> second it last fired
    alerts = []                                                   # (second, problem, message)

    def alert(problem, message):
        if secs - last_alert.get(problem, -10**9) < 30:           # repeat at most every 30 s
            return
        last_alert[problem] = secs
        alerts.append((secs, problem, message))
        beep = "" if a.no_beep else "\a"
        print(f"{beep}  !! ALERT {secs // 60:02d}:{secs % 60:02d}  {message}")

    try:
        for bpm, quality in source:
            secs += 1
            if quality == 1 and bpm > 0:
                valid.append(bpm)
                run["nosignal"] = 0
                run["stop"] = run["stop"] + 1 if bpm >= maxhr else 0
                run["above"] = run["above"] + 1 if bpm > high else 0
                run["below"] = run["below"] + 1 if (bpm < low and secs / 60 >= a.warmup_min) else 0
                if bpm < low:
                    below += 1; label = "below"
                elif bpm > high:
                    above += 1; label = "ABOVE"
                else:
                    inz += 1; label = "in zone"
                if run["stop"] >= 3:
                    alert("stop", f"STOP: heart rate {bpm} is at or above the maximum ({maxhr}). "
                                  "Stop exercising and check on the participant.")
                elif run["above"] >= a.alert_seconds:
                    alert("above", f"Heart rate {bpm} is above the zone ({low:.0f}-{high:.0f}). Slow down.")
                elif run["below"] >= a.alert_seconds:
                    alert("below", f"Heart rate {bpm} is below the zone ({low:.0f}-{high:.0f}). Speed up a little.")
            else:
                label = "no signal"
                run.update(stop=0, above=0, below=0, nosignal=run["nosignal"] + 1)
                if run["nosignal"] >= 15:
                    alert("nosignal", "No heart-rate signal for 15 seconds. Check the finger on the sensor.")
            if secs % 5 == 0 or label == "ABOVE":
                shown = f"{bpm:3d} bpm" if quality else "  -- bpm"
                print(f"  {secs // 60:02d}:{secs % 60:02d}  {shown}  {label}")
            if secs >= total_s:
                break
    except KeyboardInterrupt:
        print("\nStopped early.")

    if not valid:
        sys.exit("No valid heart-rate readings were received, so nothing was saved. "
                 "Check the finger is on the sensor and the port is right.")

    # Seconds with no signal are not counted in any zone. Round so zones never exceed minutes_done.
    minutes_done = round(secs / 60, 1)
    result = {
        "session_date": str(date.today()),
        "equipment": a.equipment,
        "minutes_done": minutes_done,
        "prescribed_min": a.minutes,
        "avg_hr": int(round(sum(valid) / len(valid))),
        "peak_hr": max(valid),
        "min_in_zone": round(inz / 60, 1),
        "min_below_zone": round(below / 60, 1),
        "min_above_zone": round(above / 60, 1),
    }
    result["min_in_zone"] = min(result["min_in_zone"], minutes_done)
    print("\nResult:")
    for k in ("minutes_done", "avg_hr", "peak_hr", "min_in_zone", "min_below_zone", "min_above_zone"):
        print(f"  {k:15s} {result[k]}")
    lost = secs - len(valid)
    if lost:
        print(f"  ({lost} s had no signal and are not counted in any zone)")
    if alerts:
        kinds = {}
        for _, problem, _ in alerts:
            kinds[problem] = kinds.get(problem, 0) + 1
        print("  Alerts raised: " + ", ".join(f"{n} x {k}" for k, n in kinds.items()))
    else:
        print("  No alerts.")

    result["effort"] = ask_int("\nEffort 1 (very easy) to 10 (maximal)", 1, 10, 5)
    result["pain"] = ask_int("Pain 0 (none) to 10 (worst)", 0, 10, 0)

    if a.dry_run:
        print("\n--dry-run: not saved.")
        return
    r = requests.post(f"{a.api}/api/participants/{a.participant_id}/sessions",
                      json={"session": result, "sets": []}, headers=headers, timeout=30)
    if r.ok:
        print("\nSaved. It will show under the participant's recent sessions.")
    else:
        try:
            msg = r.json().get("error", r.status_code)
        except ValueError:
            msg = f"HTTP {r.status_code}"
        sys.exit(f"\nNot saved: {msg}")


if __name__ == "__main__":
    main()