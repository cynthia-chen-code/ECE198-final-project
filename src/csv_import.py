"""
CSV importer for CCCARE. The real work happens in the database function public.import_row
(database/import_functions.sql); this file only reads CSV files and calls it once per row.

CSV format (UTF-8, first row = column names, one file per table, participant_id in every file):
    participants.csv  participant_id, first_name, last_name, date_of_birth, phone, email, street,
                      city, province, postal_code, limitations, resting_hr, max_hr
    doses.csv         participant_id, dose_id, doses_type, category, exercise, dose_version, dose_status,
                      created_date, duration_min, intensity_low_bpm, intensity_high_bpm, load_kg, dose_sets, reps
    appointments.csv  participant_id, appt_datetime, appt_type, appt_status
    sessions.csv      participant_id, session_date, equipment, minutes_done, prescribed_min, avg_hr, peak_hr,
                      min_in_zone, min_below_zone, min_above_zone, effort, pain, pain_location, participant_request
    resistance.csv    participant_id, session_date, category, exercise, set_num, reps_completed, load_kg, form_ok
Dates are YYYY-MM-DD, appointment times are YYYY-MM-DD HH:MM:SS. Empty cells are fine.

Usage from a script:   python csv_import.py path/to/csv_folder
Usage from Flask:      result = import_csv("sessions", uploaded_file_text_stream)

Safe to run twice: rows that already exist are skipped. A bad row is reported with its row number
and the reason, and does not stop the rest of the file.
"""
import csv
import json
import sys

from sqlalchemy import text

from models import app, db

# participants first: each patient's own tables are created when the participant is imported
IMPORT_ORDER = ["participants", "doses", "appointments", "sessions", "resistance"]


def import_csv(kind, file_obj):
    """Import one CSV (open text file or uploaded stream). Returns
    {"inserted": n, "skipped": n, "errors": ["sessions.csv row 5: effort must be between 1 and 10", ...]}"""
    result = {"inserted": 0, "skipped": 0, "errors": []}
    reader = csv.DictReader(file_obj)
    for row_number, row in enumerate(reader, start=2):        # row 1 is the header
        clean = {key.strip(): (value.strip() if value and value.strip() else None)
                 for key, value in row.items() if key}
        outcome = db.session.execute(
            text("SELECT public.import_row(:kind, CAST(:row AS jsonb))"),
            {"kind": kind, "row": json.dumps(clean)},
        ).scalar()
        if outcome == "inserted":
            result["inserted"] += 1
        elif (outcome or "").startswith("skipped"):
            result["skipped"] += 1
        else:
            result["errors"].append(f"{kind}.csv row {row_number}: {outcome.removeprefix('error: ')}")
    db.session.commit()
    return result


def import_folder(folder):
    """Import every CSV in a folder, in the right order. Returns {kind: result}."""
    summary = {}
    for kind in IMPORT_ORDER:
        try:
            with open(f"{folder}/{kind}.csv", newline="", encoding="utf-8") as f:
                summary[kind] = import_csv(kind, f)
        except FileNotFoundError:
            summary[kind] = {"inserted": 0, "skipped": 0, "errors": [f"{kind}.csv not found"]}
    return summary


if __name__ == "__main__":
    with app.app_context():
        for kind, r in import_folder(sys.argv[1]).items():
            print(f"{kind}: {r['inserted']} inserted, {r['skipped']} skipped, {len(r['errors'])} errors")
            for message in r["errors"][:20]:
                print("   ", message)
