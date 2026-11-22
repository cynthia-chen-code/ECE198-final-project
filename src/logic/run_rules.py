"""
For every patient this script:
1. switches to that patient's schema
2. SELECTs the rows the rules need
3. hands them to rulemaking.evaluate_patient
4. builds the long-form reason (reasons.py)
5. INSERTs each suggestion into that patient's suggestions table
"""

import os
from datetime import date, datetime, time, timedelta

from models import (app, db, Appointment, Dose, Session, Suggestion,
                    patient_schema, list_patients)
from . import reasons
from . import rulemaking

CATALOG_PATH = os.path.join("data", "reference", "exercise_catalog.csv")

# ---------------------------------------------------------------------------
# as_of_date(): the "pretend today" for the rules. NEVER date.today().
# ---------------------------------------------------------------------------
_AS_OF = None


def as_of_date():
    """1) AS_OF_DATE env var if set (e.g. 2026-11-01), otherwise
       2) the latest session_date across ALL patients (the dataset's 'today')."""
    global _AS_OF
    if _AS_OF is not None:
        return _AS_OF
    env = os.environ.get("AS_OF_DATE")
    if env:
        _AS_OF = date.fromisoformat(env)
        return _AS_OF
    latest = None
    for pid in [p.participant_id for p in list_patients()]:
        db.session.expunge_all()
        with patient_schema(pid):
            d = db.session.query(db.func.max(Session.session_date)).scalar()
            if d and (latest is None or d > latest):
                latest = d
    if latest is None:
        raise RuntimeError("No sessions in any schema; set AS_OF_DATE.")
    _AS_OF = latest
    return _AS_OF


# ---------------------------------------------------------------------------
# Data fetching: each function = one SELECT, run inside patient_schema().
# ---------------------------------------------------------------------------

def fetch_sessions(as_of):
    """All sessions up to as_of, newest first."""
    return (Session.query
            .filter(Session.session_date <= as_of)
            .order_by(Session.session_date.desc())
            .all())


def fetch_appointments(as_of):
    """attended/missed appointments up to the end of as_of's day, newest first."""
    next_day = datetime.combine(as_of + timedelta(days=1), time.min)
    return (Appointment.query
            .filter(Appointment.appt_status.in_(["attended", "missed"]))
            .filter(Appointment.appt_datetime < next_day)
            .order_by(Appointment.appt_datetime.desc())
            .all())


def fetch_active_doses():
    return Dose.query.filter_by(dose_status="active").all()


def already_pending(rule_name, dose_id):
    """True if this rule already has a pending suggestion (for this dose).
    Stops duplicates if the rules are run twice."""
    q = Suggestion.query.filter_by(status="pending", rule_name=rule_name)
    q = q.filter(Suggestion.target_dose_id.is_(None) if dose_id is None
                 else Suggestion.target_dose_id == dose_id)
    return q.first() is not None


# ---------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------

def run_rules_for_all_patients(catalog_path=CATALOG_PATH):
    global _AS_OF
    _AS_OF = None                      # recompute "today" so new imports are picked up
    as_of = as_of_date()
    catalog = rulemaking.load_exercise_catalog(catalog_path)
    summary = {}                       # participant_id -> [rule names saved]

    for pid in [p.participant_id for p in list_patients()]:
        # Different schemas reuse the same ids (dose names, suggestion 1, ...),
        # so never let SQLAlchemy's cache carry rows from one patient to the next.
        db.session.expunge_all()

        with patient_schema(pid) as patient:
            sessions = fetch_sessions(as_of)
            appointments = fetch_appointments(as_of)
            doses = fetch_active_doses()
            aerobic = next((d for d in doses if d.doses_type == "aerobic"), None)
            resistance = [d for d in doses if d.doses_type == "resistance"]

            found = rulemaking.evaluate_patient(
                patient, sessions, appointments, aerobic, resistance, catalog)

            patient_data = {
                "participant": patient,
                "sessions": sessions,
                "appointments": appointments,
                "aerobic_dose": aerobic,
                "resistance_doses": resistance,
            }

            saved = []
            for s in found:
                if already_pending(s["rule_name"], s["target_dose_id"]):
                    continue
                builder = reasons.REASON_BUILDERS.get(s["rule_name"])
                if builder:
                    try:
                        s["reason"] = builder(s, patient_data)
                    except Exception as e:      # fall back to the short reason
                        print(f"reason builder failed for {pid}/{s['rule_name']}: {e}")
                db.session.add(Suggestion(**s))
                saved.append(s["rule_name"])

            db.session.flush()         # patient_schema() commits when the block ends
            summary[pid] = saved

    return summary


run_all = run_rules_for_all_patients   # old name still works


if __name__ == "__main__":
    with app.app_context():
        print(f"as_of_date = {as_of_date()}")
        for pid, names in run_rules_for_all_patients().items():
            print(f"{pid}: {', '.join(names) if names else '-'}")
