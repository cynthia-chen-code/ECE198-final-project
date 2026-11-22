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