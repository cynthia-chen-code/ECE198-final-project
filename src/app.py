"""Flask API for CCCare. ONE app and ONE db, both defined in models.py."""
import io
from datetime import datetime

from flask import request, jsonify

from models import (app, db, Suggestion, patient_schema, list_patients,
                    active_doses, recent_sessions, upcoming_appointments,
                    pending_suggestions)
from csv_import import import_csv, IMPORT_ORDER
from run_rules import run_rules_for_all_patients, as_of_date
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


def num(v):
    """Decimal -> float so JSON gives real numbers."""
    return float(v) if v is not None else None


def person(p):
    return {"participant_id": p.participant_id, "full_name": p.full_name,
            "date_of_birth": str(p.date_of_birth) if p.date_of_birth else None,
            "phone": p.phone, "email": p.email, "city": p.city,
            "resting_hr": p.resting_hr, "max_hr": p.max_hr,
            "limitations": p.limitations}


@app.get("/")
def health():
    return {"status": "ok"}


# ------------------------------------------------------------- participants
@app.get("/api/participants")
def api_participants():
    return jsonify(data=[person(p) for p in list_patients()])


@app.get("/api/participants/<participant_id>")
def api_participant_detail(participant_id):
    db.session.expunge_all()
    try:
        with patient_schema(participant_id) as p:
            info = person(p)
            doses = [{"dose_id": d.dose_id, "type": d.doses_type, "category": d.category,
                      "exercise": d.exercise, "duration_min": num(d.duration_min),
                      "intensity_low_bpm": d.intensity_low_bpm,
                      "intensity_high_bpm": d.intensity_high_bpm,
                      "load_kg": num(d.load_kg), "sets": d.dose_sets, "reps": d.reps}
                     for d in active_doses()]
            sessions = [{"date": str(s.session_date), "done_min": num(s.minutes_done),
                         "prescribed_min": num(s.prescribed_min), "in_zone": num(s.min_in_zone),
                         "below_zone": num(s.min_below_zone), "above_zone": num(s.min_above_zone),
                         "effort": s.effort, "pain": s.pain,
                         "pain_location": s.pain_location, "request": s.participant_request}
                        for s in recent_sessions(limit=10)]
            appts = [{"when": str(a.appt_datetime), "type": a.appt_type}
                     for a in upcoming_appointments()]
            pending = len(pending_suggestions())
    except ValueError:
        return jsonify(error="participant not found"), 404
    return jsonify(participant=info, doses=doses, sessions=sessions,
                   appointments=appts, pending_suggestions=pending)


# -------------------------------------------------------------------- rules
@app.post("/api/rules/run")
def api_run_rules():
    try:
        summary = run_rules_for_all_patients()
    except Exception as e:
        db.session.rollback()
        return jsonify(error=f"Rule run failed: {e}"), 500
    return jsonify(as_of=str(as_of_date()), summary=summary)


@app.get("/api/suggestions")
def api_suggestions():
    status = request.args.get("status", "pending")
    only_pid = request.args.get("participant_id")
    out = []
    for pid in [p.participant_id for p in list_patients()]:
        if only_pid and pid != only_pid:
            continue
        db.session.expunge_all()
        with patient_schema(pid):
            rows = (Suggestion.query.filter_by(status=status)
                    .order_by(Suggestion.created_at).all())
            out += [{"participant_id": pid, "suggestion_id": r.suggestion_id,
                     "rule_name": r.rule_name, "reason": r.reason,
                     "suggestion": r.suggestion, "proposed_change": r.proposed_change,
                     "status": r.status} for r in rows]
    return jsonify(data=out)


@app.post("/api/suggestions/<participant_id>/<int:suggestion_id>/decision")
def api_decide(participant_id, suggestion_id):
    body = request.get_json(silent=True) or {}
    decision = body.get("decision")
    if decision not in ("approved", "rejected"):
        return jsonify(error="decision must be 'approved' or 'rejected'"), 400
    db.session.expunge_all()
    try:
        with patient_schema(participant_id):
            s = db.session.get(Suggestion, suggestion_id)
            if s is None:
                return jsonify(error="not found"), 404
            if s.status != "pending":
                return jsonify(error=f"already {s.status}"), 409
            s.status = decision
            s.decided_at = datetime.utcnow()
            s.decided_by_staff_id = body.get("staff_id")   # optional; must exist in public.staff
            db.session.flush()                              # patient_schema commits on exit
    except ValueError:
        return jsonify(error="participant not found"), 404
    return jsonify(ok=True)


# ------------------------------------------------------------------- import
@app.post("/api/import/<kind>")
def api_import(kind):
    if kind not in IMPORT_ORDER:
        return jsonify(error=f"kind must be one of {IMPORT_ORDER}"), 400
    f = request.files.get("file")
    if f is None or not f.filename.lower().endswith(".csv"):
        return jsonify(error="Please upload a .csv file"), 400
    try:
        # utf-8-sig strips the invisible BOM Excel adds
        stream = io.StringIO(f.read().decode("utf-8-sig"), newline="")
        return jsonify(import_csv(kind, stream))
    except UnicodeDecodeError:
        return jsonify(error="File must be UTF-8 encoded"), 400
    except Exception as e:
        db.session.rollback()
        return jsonify(error=f"Import failed: {e}"), 500


session = requests.Session()

# Define a retry strategy
retry_strategy = Retry(
    total=5,  # Total number of retries
    backoff_factor=1,  # Waits 1 second between retries, then 2s, 4s, 8s...
    status_forcelist=[429, 500, 502, 503, 504],  # Status codes to retry on
    method_whitelist=["HEAD", "GET", "OPTIONS"]  # Methods to retry
)
adapter = HTTPAdapter(max_retries=retry_strategy)
session.mount("http://", adapter)
session.mount("https://", adapter)

# Make a request
try:
    response = session.get("https://example.com")
    response.raise_for_status()  # Raise an exception for HTTP errors
    print(response.content)  # Handle the response
except requests.exceptions.ConnectionError as e:
    print(f"Error connecting to the server: {e}")
except requests.exceptions.HTTPError as e:
    print(f"HTTP error occurred: {e}")
except requests.exceptions.RequestException as e:
    print(f"An error occurred: {e}")

if __name__ == "__main__":
    app.run(debug=True, port=5001)

