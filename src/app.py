import io

from datetime import datetime

from flask import request, jsonify

from models import (app, db, Suggestion, patient_schema, list_patients,
                    active_doses, recent_sessions, upcoming_appointments,
                    pending_suggestions)
from csv_import import import_csv, IMPORT_ORDER
from session_entry import (add_session, add_participant, schedule_appointment,
                           change_appointment_status, get_appointments, add_staff_member,
                           get_staff, change_staff_active, get_doses, save_dose,
                           decide_suggestion)
from logic.run_rules import run_rules_for_all_patients, as_of_date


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
            sessions = [{"date": str(s.session_date), "equipment": s.equipment,
                         "done_min": num(s.minutes_done),
                         "prescribed_min": num(s.prescribed_min),
                         "avg_hr": num(s.avg_hr), "peak_hr": s.peak_hr,
                         "in_zone": num(s.min_in_zone),
                         "below_zone": num(s.min_below_zone), "above_zone": num(s.min_above_zone),
                         "effort": s.effort, "pain": s.pain,
                         "pain_location": s.pain_location, "request": s.participant_request}
                        for s in recent_sessions(limit=10)]
            appts = [{"when": str(a.appt_datetime), "type": a.appt_type}
                     for a in upcoming_appointments()]
            pending = len(pending_suggestions())
            resistance = [{"date": str(s.session_date), "category": r.category,
                           "exercise": r.exercise, "set": r.set_num,
                           "reps": r.reps_completed, "load_kg": num(r.load_kg),
                           "form_ok": r.form_ok}
                          for s in recent_sessions(limit=10)
                          for r in sorted(s.resistance_sets, key=lambda x: (x.exercise or "", x.set_num or 0))]            
    except ValueError:
        return jsonify(error="participant not found"), 404
    return jsonify(participant=info, doses=doses, sessions=sessions, resistance=resistance,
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
    result = decide_suggestion(participant_id, suggestion_id, decision, body.get("staff_id"))
    if result.startswith("error:"):
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True, result=result)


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

@app.post("/api/participants/<participant_id>/sessions")
def api_add_session(participant_id):
    """Body: {"session": {session_date, equipment, minutes_done, ...}, "sets": [{exercise, ...}, ...]}"""
    body = request.get_json(silent=True) or {}
    result = add_session(participant_id, body.get("session") or {}, body.get("sets") or [])
    if result not in ("inserted", "sets added"):
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True, result=result), 201


@app.post("/api/participants")
def api_add_participant():
    """Body: {participant_id, first_name, last_name, date_of_birth, phone, email, street,
    city, province, postal_code, limitations, resting_hr, max_hr}"""
    body = request.get_json(silent=True) or {}
    result = add_participant(body)
    if result != "inserted":
        return jsonify(error=result.split(": ", 1)[-1]), 400
    return jsonify(ok=True, participant_id=body.get("participant_id")), 201

@app.get("/api/participants/<participant_id>/appointments")
def api_list_appointments(participant_id):
    rows = get_appointments(participant_id)
    if rows is None:
        return jsonify(error="participant not found"), 404
    return jsonify(data=rows)


@app.post("/api/participants/<participant_id>/appointments")
def api_schedule_appointment(participant_id):
    """Body: {"appt_datetime": "2026-12-01 10:00", "appt_type": "training", "appt_status": "scheduled"}"""
    body = request.get_json(silent=True) or {}
    result = schedule_appointment(participant_id, body.get("appt_datetime"),
                                  body.get("appt_type"), body.get("appt_status") or "scheduled")
    if result != "inserted":
        return jsonify(error=result.split(": ", 1)[-1]), 400
    return jsonify(ok=True), 201


@app.post("/api/participants/<participant_id>/appointments/<int:appt_id>/status")
def api_appointment_status(participant_id, appt_id):
    """Body: {"status": "attended"}  (attended, missed, cancelled or scheduled)"""
    body = request.get_json(silent=True) or {}
    result = change_appointment_status(participant_id, appt_id, body.get("status"))
    if result != "updated":
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True)

@app.get("/api/staff")
def api_list_staff():
    return jsonify(data=get_staff(request.args.get("active") == "1"))


@app.post("/api/staff")
def api_add_staff():
    """Body: {first_name, last_name, role, email, phone}"""
    result = add_staff_member(request.get_json(silent=True) or {})
    if result != "inserted":
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True), 201


@app.post("/api/staff/<int:staff_id>/active")
def api_staff_active(staff_id):
    """Body: {"active": true} or {"active": false}"""
    active = (request.get_json(silent=True) or {}).get("active")
    if not isinstance(active, bool):
        return jsonify(error="active must be true or false"), 400
    result = change_staff_active(staff_id, active)
    if result != "updated":
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True)


@app.get("/api/participants/<participant_id>/doses")
def api_list_doses(participant_id):
    rows = get_doses(participant_id, request.args.get("history") == "1")
    if rows is None:
        return jsonify(error="participant not found"), 404
    return jsonify(data=rows)


@app.post("/api/participants/<participant_id>/doses")
def api_save_dose(participant_id):
    """Body: {doses_type, category, exercise, load_kg, dose_sets, reps, duration_min,
    intensity_low_bpm, intensity_high_bpm, approved_by_staff_id}"""
    result = save_dose(participant_id, request.get_json(silent=True) or {})
    if result.startswith("error:"):
        return jsonify(error=result.removeprefix("error: ")), 400
    return jsonify(ok=True, result=result), 201

if __name__ == "__main__":
    app.run(debug=True, port=5001)



