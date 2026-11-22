"""Saves one session (plus its resistance sets) that staff typed into the app.

The real work, and all the checking, happens in the database function public.add_session
(database/import_functions.sql). It is all-or-nothing: if the session or any set is
rejected, nothing is saved. This file only calls it and commits or rolls back.
"""
import json

from sqlalchemy import text

from models import db


def add_session(participant_id, session, sets=None):
    """Returns "inserted", "sets added", or "error: <clear message>" (nothing saved)."""
    result = db.session.execute(
        text("SELECT public.add_session(:pid, CAST(:session AS jsonb), CAST(:sets AS jsonb))"),
        {"pid": participant_id,
         "session": json.dumps(session or {}),
         "sets": json.dumps(sets or [])},
    ).scalar()
    if result in ("inserted", "sets added"):
        db.session.commit()
    else:
        db.session.rollback()
    return result


def add_participant(row):
    """Create one participant (and their own schema). Returns 'inserted' or a message."""
    result = db.session.execute(
        text("SELECT public.import_row('participants', CAST(:row AS jsonb))"),
        {"row": json.dumps(row or {})},
    ).scalar()
    if result == "inserted":
        db.session.commit()
    else:
        db.session.rollback()
    return result

def _run(sql, **params):
    return db.session.execute(text(sql), params).scalar()


def schedule_appointment(participant_id, appt_datetime, appt_type, appt_status="scheduled"):
    """Returns 'inserted' or a message starting 'error:' / 'skipped:' (nothing saved)."""
    row = {"participant_id": participant_id, "appt_datetime": appt_datetime,
           "appt_type": appt_type, "appt_status": appt_status}
    result = _run("SELECT public.import_row('appointments', CAST(:row AS jsonb))", row=json.dumps(row))
    if result == "inserted":
        db.session.commit()
    else:
        db.session.rollback()
    return result


def change_appointment_status(participant_id, appt_id, status):
    """Returns 'updated' or 'error: <message>'."""
    result = _run("SELECT public.set_appointment_status(:pid, :aid, :st)",
                  pid=participant_id, aid=appt_id, st=status)
    if result == "updated":
        db.session.commit()
    else:
        db.session.rollback()
    return result


def get_appointments(participant_id):
    """List of appointments (newest first), or None if the participant does not exist."""
    rows = _run("SELECT public.list_appointments(:pid)", pid=participant_id)
    db.session.rollback()
    return json.loads(rows) if isinstance(rows, str) else rows

def add_staff_member(row):
    """Returns 'inserted' or 'error: <message>'."""
    result = _run("SELECT public.add_staff(CAST(:row AS jsonb))", row=json.dumps(row or {}))
    if result == "inserted":
        db.session.commit()
    else:
        db.session.rollback()
    return result


def get_staff(active_only=False):
    rows = _run("SELECT public.list_staff(:a)", a=bool(active_only))
    db.session.rollback()
    return json.loads(rows) if isinstance(rows, str) else rows


def change_staff_active(staff_id, active):
    result = _run("SELECT public.set_staff_active(:i, :a)", i=staff_id, a=bool(active))
    if result == "updated":
        db.session.commit()
    else:
        db.session.rollback()
    return result


def get_doses(participant_id, history=False):
    """Active doses (or all versions with history=True); None if the participant does not exist."""
    rows = _run("SELECT public.list_doses(:pid, :h)", pid=participant_id, h=bool(history))
    db.session.rollback()
    return json.loads(rows) if isinstance(rows, str) else rows


def save_dose(participant_id, dose):
    """Returns 'created', 'updated (version N)' or 'error: <message>'."""
    result = _run("SELECT public.set_dose(:pid, CAST(:d AS jsonb))",
                  pid=participant_id, d=json.dumps(dose or {}))
    if result.startswith("error:"):
        db.session.rollback()
    else:
        db.session.commit()
    return result


def decide_suggestion(participant_id, suggestion_id, decision, staff_id=None):
    """Approve or reject a suggestion; approving applies it to the prescription.
    Returns 'rejected', 'approved', 'approved (prescription updated)' or 'error: <message>'."""
    result = _run("SELECT public.decide_suggestion(:pid, :sid, :dec, :staff)",
                  pid=participant_id, sid=suggestion_id, dec=decision, staff=staff_id)
    if result.startswith("error:"):
        db.session.rollback()
    else:
        db.session.commit()
    return result