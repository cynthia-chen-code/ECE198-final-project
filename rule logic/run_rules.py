"""
for every patient it: 
1. switches to that patient's schema
2. SELECTs rows and rules needed
3. hands them to evaluating patient
4. INSERTS each suggestion into a patients suggestion table

"""

import os                                   # read environment variables
from datetime import date, datetime, time, timedelta

from models import (app, db, Participant, Appointment, Dose,
                    Session, Suggestion, patient_schema, list_patients)
import rulemaking                                # our pure-logic rules

CATALOG_PATH = os.path.join("data", "reference", "exercise_catalog.csv")

# ---------------------------------------------------------------------------
# as_of_date(): the "pretend today" for the rules. NEVER date.today().
# ---------------------------------------------------------------------------
_AS_OF = None                               # cached after the first call


def as_of_date():
    """1) AS_OF_DATE env var if set (e.g. 2026-11-01), otherwise
       2) the latest session_date across ALL patients (the dataset's 'today')."""
    global _AS_OF                           # we're changing the module-level variable
    if _AS_OF is not None:
        return _AS_OF
    env = os.environ.get("AS_OF_DATE")
    if env:
        _AS_OF = date.fromisoformat(env)    # "2026-11-01" -> date(2026, 11, 1)
        return _AS_OF
    latest = None
    for p in list_patients():               # SELECT * FROM public.participants ORDER BY full_name
        with patient_schema(p.participant_id):
            d = db.session.query(db.func.max(Session.session_date)).scalar()
            # SQL: SELECT max(session_date) FROM sessions;   (in that patient's schema)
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
    """All sessions up to as_of, newest first.
    SQL: SELECT * FROM sessions WHERE session_date <= :as_of
         ORDER BY session_date DESC;"""
    return (Session.query
            .filter(Session.session_date <= as_of)
            .order_by(Session.session_date.desc())
            .all())


def fetch_appointments(as_of):
    """
    attended/missed appointments up to end of f day, organized by newest first. appt_datetime is a time stamp
    and day is cut off at 00:00; 
    """

    next_day = datetime.combine(as_of + timedelta(days=1), time.min)
    return (Appointment.query
            .filter(Appointment.appt_status.in_(["attended", "missed"]))
            .filter(Appointment.appt_datetime < next_day)
            .order_by(Appointment.appt_datetime.desc())
            .all())

def fetch_active_doses(): 
    """SQL: SELECT * FROM doses WHERE dose_status = 'active';"""
    return Dose.query.filter_by(dose_status="active").all()


def already_pending(rule_name, dose_id):
    """True if this rule already has a pending suggestion (for this dose).
    Stops duplicates if run_rules.py is run twice.
    SQL: SELECT 1 FROM suggestions WHERE status='pending'
         AND rule_name=:r AND target_dose_id IS NOT DISTINCT FROM :d LIMIT 1;"""
    q = Suggestion.query.filter_by(status="pending", rule_name=rule_name)
    q = q.filter(Suggestion.target_dose_id.is_(None) if dose_id is None
                 else Suggestion.target_dose_id == dose_id)
    return q.first() is not None

#MAIN LOOP
def run_all(catalog_path=CATALOG_PATH):
    as_of = as_of_date()
    catalog = rulemaking.load_catalog(catalog_path)
    summary = {}                                        # participant_id -> [rule names]

    for pid in [p.participant_id for p in list_patients()]:
        # Different schemas can reuse the same IDs (dose 'D1' in patient_1 AND
        db.session.expunge_all()

        with patient_schema(pid) as patient:            # SET search_path TO "patient_N", public
            sessions = fetch_sessions(as_of)
            appointments = fetch_appointments(as_of)
            doses = fetch_active_doses()
            aerobic = next((d for d in doses if d.doses_type == "aerobic"), None)
            resistance = [d for d in doses if d.doses_type == "resistance"]

            found = rulemaking.evaluate_patient(patient, sessions, appointments,
                                           aerobic, resistance, catalog)

            saved = []
            for s in found:
                if already_pending(s["rule_name"], s["target_dose_id"]):
                    continue
                db.session.add(Suggestion(**s))          # ** unpacks the dict into columns
                # SQL (on flush): INSERT INTO suggestions (rule_name, reason, suggestion,
                #     target_dose_id, proposed_change) VALUES (...);
                # participant_id, status, created_at are filled by DB/model defaults.
                saved.append(s["rule_name"])

            db.session.flush()
            summary[pid] = saved

    return summary


if __name__ == "__main__":
    with app.app_context():                            
        print(f"as_of_date = {as_of_date()}")
        for pid, names in run_all().items():
            print(f"{pid}: {', '.join(names) if names else '-'}")
