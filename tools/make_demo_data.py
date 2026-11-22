"""
Generates synthetic CCCARE demo dataset

Writes:
  database/demo_data.sql --> loads everything into a newly built schema
  data/reference/exercise_catalog.csv --> used by rule R-8

Targets: 18 participants, 340 appointments, 336 doses,
266 sessions, 2,381 resistance rows. Counts are asserted at the end.

Designed so rules give: exactly one suggestion each for P001-P008
(aerobic_too_easy, aerobic_too_hard, aerobic_progress, safety_pain,
missed_sessions, participant_request, load_progression, new_exercises)
and none for P009-P018. P012's prescribed minutes change on Oct 5.

Run:  python make_demo_data.py   (same output every time: fixed random seed)
"""
import csv
import os
import random
from datetime import date, datetime, timedelta

random.seed(198)
OUT_SQL = os.path.join("out", "database", "demo_data.sql")
OUT_CAT = os.path.join("out", "data", "reference", "exercise_catalog.csv")

BASE = date(2026, 9, 21)           # first session slot
N_SLOTS = 15                       # session slots per patient (P005 only uses 11)
NSESS = {i: 5 for i in range(1, 19)}
NSESS[5] = 4                       # P005 attends 4, then misses the next 4 appointments
NSESS[8] = 12                      # R-8 (new exercises) needs 12+ sessions on the same exercises
NSESS[12] = 10                     # needs sessions before AND after Oct 5
TSLOTS = {i: NSESS[i] + (4 if i == 5 else 0) for i in NSESS}   # slots incl. P005's missed ones
MAX_WEEKS = 6

FIRST = ["Alex", "Sam", "Jamie", "Casey", "Morgan", "Riley", "Taylor", "Jordan", "Avery",
         "Quinn", "Drew", "Robin", "Skyler", "Reese", "Rowan", "Parker", "Devon", "Emerson"]
LAST = ["Test", "Example", "Sample", "Demo", "Placeholder", "Fictional", "Mockup", "Trial",
        "Pilot", "Specimen", "Standard", "Model", "Dummy", "Practice", "Generic", "Typical",
        "Nominal", "Average"]
CONDITIONS = [
    ("coronary artery disease", "active"), ("hypertension", "active"),
    ("type 2 diabetes", "active"), ("knee osteoarthritis", "active"),
    ("atrial fibrillation", "active"), ("COPD", "active"),
    ("heart failure (stable)", "active"), ("hip fracture recovery", "resolved"), ("osteoporosis", "active"),
]
BETA = ("metoprolol", "50 mg")
OTHER_MEDS = [("atorvastatin", "20 mg"), ("ramipril", "5 mg"), ("metformin", "500 mg"),
              ("aspirin", "81 mg"), ("amlodipine", "5 mg")]
LIMITS = [None, None, "left knee pain on stairs", None, "limited shoulder range, right",
          None, "lower back stiffness", None, None, "balance: uses a cane", None, None,
          "reduced hip mobility", None, None, "avoid overhead lifting", None, None]
EQUIP = ["treadmill", "recumbent bike", "elliptical"]
STAFF = [("Jordan", "Lee", "kinesiologist"), ("Riley", "Chen", "physiotherapist"),
         ("Morgan", "Patel", "clinical exercise physiologist"), ("Taylor", "Singh", "kinesiologist")]

# (category, exercise) for the six active resistance doses; A day = first 3, B day = last 3
RES = [("Squat/Lunge", "Goblet Squat"), ("Push", "Chest Press"), ("Hinge", "Glute Bridge"),
       ("Pull", "Seated Row"), ("Carry", "Farmer's Carry"), ("Core", "Plank")]
MOBILITY = ["Arm Rainbows", "Standing Hip Opener"]
STRETCH = ["Hamstring Stretch", "Calf Stretch"]

CATALOG = [
    ("Mobility", "Arm Rainbows"), ("Mobility", "Standing Hip Opener"), ("Mobility", "Airplane"),
    ("Mobility", "Thoracic Spine Rotation"), ("Mobility", "Wall Angels"), ("Mobility", "Scapular Squeezes"),
    ("Squat/Lunge", "Goblet Squat"), ("Squat/Lunge", "Ball Squat"), ("Squat/Lunge", "Step-up"),
    ("Squat/Lunge", "Lunge"), ("Squat/Lunge", "Wall Sit"), ("Squat/Lunge", "Box Squat"),
    ("Push", "Chest Press"), ("Push", "Incline Press"), ("Push", "Shoulder Press"),
    ("Push", "Wall Push-up"), ("Push", "Chest Fly"),
    ("Hinge", "Glute Bridge"), ("Hinge", "Romanian Deadlift"), ("Hinge", "Good Morning"),
    ("Hinge", "Stability Ball Leg Curl"),
    ("Pull", "Seated Row"), ("Pull", "Lat Pulldown"), ("Pull", "Resistance Band Row"),
    ("Pull", "Reverse Fly"), ("Pull", "Bicep Curl"),
    ("Carry", "Farmer's Carry"), ("Carry", "Suitcase Carry"),
    ("Core", "Plank"), ("Core", "Side Plank"), ("Core", "Bird Dog"), ("Core", "Dead Bug"),
    ("Core", "Pallof Press"),
    ("Stretches", "Hamstring Stretch"), ("Stretches", "Calf Stretch"), ("Stretches", "Chest Doorway Stretch"),
    ("Stretches", "Hip Flexor Stretch"), ("Stretches", "Child's Pose"), ("Stretches", "Cat-Cow"),
]


def q(v):
    """SQL literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, datetime):
        return "'" + v.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(v, date):
        return "'" + v.isoformat() + "'"
    return "'" + str(v).replace("'", "''") + "'"


def slot_date(i, k):
    """Date of session slot k (0-based) for patient i: twice a week, staggered by patient."""
    start_week = MAX_WEEKS - (TSLOTS[i] + 1) // 2          # shorter programmes start later
    return BASE + timedelta(days=(start_week + k // 2) * 7 + (0 if k % 2 == 0 else 3) + (i % 3))


lines = []
add = lines.append
CSV = {k: [] for k in ("participants", "appointments", "doses", "sessions", "resistance")}
CSV_HEAD = {
    "participants": ["participant_id", "first_name", "last_name", "date_of_birth", "phone", "email", "street",
                     "city", "province", "postal_code", "limitations", "resting_hr", "max_hr"],
    "appointments": ["participant_id", "appt_datetime", "appt_type", "appt_status"],
    "doses": ["participant_id", "dose_id", "doses_type", "category", "exercise", "dose_version", "dose_status",
              "created_date", "duration_min", "intensity_low_bpm", "intensity_high_bpm", "load_kg", "dose_sets", "reps"],
    "sessions": ["participant_id", "session_date", "equipment", "minutes_done", "prescribed_min", "avg_hr", "peak_hr",
                 "min_in_zone", "min_below_zone", "min_above_zone", "effort", "pain", "pain_location",
                 "participant_request"],
    "resistance": ["participant_id", "session_date", "category", "exercise", "set_num", "reps_completed", "load_kg",
                   "form_ok"],
}
counts = dict(participants=0, appointments=0, doses=0, sessions=0, resistance=0)

add("-- CCCARE demo data (synthetic: every person here is made up)")
add("-- Generated by make_demo_data.py - do not edit by hand, re-run the script instead.")
add("-- Run AFTER schema.sql on an empty database (use reset.sql first to wipe).")
add("BEGIN;")
add("")
add("INSERT INTO public.staff (first_name, last_name, role) VALUES")
add(",\n".join(f"    ({q(a)}, {q(b)}, {q(c)})" for a, b, c in STAFF) + ";")
add("")

all_session_dates = []

for i in range(1, 19):
    pid = f"P{i:03d}"
    schema = f"patient_{i}"
    first, last = FIRST[i - 1], LAST[i - 1]
    age = 65 + (i * 7) % 24                       # older adults: 65-88
    dob = date(2026 - age, 1 + (i * 5) % 12, 1 + (i * 11) % 27)
    resting = 58 + (i * 3) % 23
    maxhr = round(208 - 0.7 * age)                # age-based max HR (Tanaka), lower for older adults
    hrr = maxhr - resting
    phone = f"519-555-{100 + i:04d}"
    email = f"{first.lower()}.{last.lower()}@example.com"
    street = f"{10 + i} Example Rd"
    postal = f"N2{'JKLTV'[i % 5]} {1 + i % 9}{chr(66 + i % 6)}{2 + i % 7}"
    counts["participants"] += 1
    postal_csv = postal
    CSV["participants"].append([pid, first, last, dob, phone, email, street, "Waterloo", "ON", postal, LIMITS[i - 1], resting, maxhr])

    add(f"-- ==================== {pid} {first} {last} ({schema}) ====================")
    add(f"SELECT public.create_patient({q(pid)}, {q(first)}, {q(last)}, {q(dob)}, {q(phone)}, "
        f"{q(email)}, {q(street)}, 'Waterloo', 'ON', {q(postal)}, {q(LIMITS[i - 1])}, {resting}, {maxhr});")

    # ---------- doses ----------
    doses = []          # dicts
    aer_dur = 15 if i in (4, 9, 14) else 20
    low = resting + round(0.40 * hrr)
    high = resting + round(0.60 * hrr)

    def staff_id():
        return random.choice([1, 2, 3])

    if i == 3:       # needs v1 active (the plan approves a P003 suggestion -> v2)
        doses.append(dict(id=f"{pid}-AER-v1", type="aerobic", cat="Cardio", ex=random.choice(EQUIP),
                          ver=1, status="active", created=BASE - timedelta(days=7), dur=20,
                          lo=low, hi=high))
    elif i == 12:    # prescribed minutes change on Oct 5
        ex = random.choice(EQUIP)
        doses.append(dict(id=f"{pid}-AER-v1", type="aerobic", cat="Cardio", ex=ex, ver=1,
                          status="superseded", created=BASE - timedelta(days=14), dur=20,
                          lo=low, hi=high))
        doses.append(dict(id=f"{pid}-AER-v2", type="aerobic", cat="Cardio", ex=ex, ver=2,
                          status="active", created=date(2026, 10, 5), dur=25, lo=low, hi=high))
    else:            # one earlier version (v1), v2 active
        ex = random.choice(EQUIP)
        doses.append(dict(id=f"{pid}-AER-v1", type="aerobic", cat="Cardio", ex=ex, ver=1,
                          status="superseded", created=BASE - timedelta(days=21),
                          dur=max(10, aer_dur - 5), lo=low - 2, hi=high - 2))
        doses.append(dict(id=f"{pid}-AER-v2", type="aerobic", cat="Cardio", ex=ex, ver=2,
                          status="active", created=BASE - timedelta(days=7), dur=aer_dur, lo=low, hi=high))

    base_loads = [7.5, 12.5, None, 12.5, 10.0, None]   # kg; None = bodyweight (lighter loads for older adults)
    scale = 0.8 + 0.05 * (i % 5)
    res_dose_ids = []
    for n, (cat, ex) in enumerate(RES):
        ld = None if base_loads[n] is None else round(base_loads[n] * scale * 2) / 2
        if i == 7 and ex == "Seated Row":
            ld = 12.5
        rotated = (n == 0 and i != 8)      # first exercise gets a new version (keeps R-8 quiet)
        did = f"{pid}-RES{n + 1}"
        if rotated:
            doses.append(dict(id=did + "-v1", type="resistance", cat=cat, ex=ex, ver=1,
                              status="superseded", created=BASE - timedelta(days=3), load=None if ld is None else ld - 2.5,
                              sets=2, reps=12))
            doses.append(dict(id=did + "-v2", type="resistance", cat=cat, ex=ex, ver=2,
                              status="active", created=slot_date(i, 3), load=ld, sets=2, reps=12))
            res_dose_ids.append(did + "-v2")
        else:
            doses.append(dict(id=did + "-v1", type="resistance", cat=cat, ex=ex, ver=1,
                              status="active", created=BASE - timedelta(days=3), load=ld, sets=2, reps=12))
            res_dose_ids.append(did + "-v1")
    for n, ex in enumerate(MOBILITY):
        doses.append(dict(id=f"{pid}-MOB{n + 1}", type="mobility", cat="Mobility", ex=ex, ver=1,
                          status="active", created=BASE - timedelta(days=3), dur=5, sets=2, reps=10))
    for n, ex in enumerate(STRETCH):
        doses.append(dict(id=f"{pid}-STR{n + 1}", type="stretches", cat="Stretches", ex=ex, ver=1,
                          status="active", created=BASE - timedelta(days=3), dur=1, sets=2, reps=1))

    cols = ("dose_id, doses_type, category, exercise, dose_version, dose_status, created_date, "
            "approved_by_staff_id, duration_min, intensity_low_bpm, intensity_high_bpm, load_kg, dose_sets, reps")
    rows = []
    for d in doses:
        rows.append("    (" + ", ".join(q(x) for x in [
            d["id"], d["type"], d["cat"], d["ex"], d["ver"], d["status"], d["created"], staff_id(),
            d.get("dur"), d.get("lo"), d.get("hi"), d.get("load"), d.get("sets"), d.get("reps")]) + ")")
    add(f"INSERT INTO {schema}.doses ({cols}) VALUES\n" + ",\n".join(rows) + ";")
    counts["doses"] += len(doses)
    for d in doses:
        CSV["doses"].append([pid, d["id"], d["type"], d["cat"], d["ex"], d["ver"], d["status"], d["created"],
                             d.get("dur"), d.get("lo"), d.get("hi"), d.get("load"), d.get("sets"), d.get("reps")])

    active_res = {d["ex"]: d for d in doses if d["type"] == "resistance" and d["status"] == "active"}
    active_aer = next(d for d in doses if d["type"] == "aerobic" and d["status"] == "active")

    # ---------- appointments ----------
    appts = []   # (datetime, type, status, tag)
    intake_dt = datetime.combine(slot_date(i, 0) - timedelta(days=4), datetime.min.time()).replace(hour=9)
    appts.append((intake_dt, "assessment", "attended", "intake"))
    n_sess = NSESS[i]
    for k in range(n_sess):
        appts.append((datetime.combine(slot_date(i, k), datetime.min.time()).replace(hour=10),
                      "training", "attended", ("sess", k)))
    if i == 5:   # last four slots all missed
        for k in range(n_sess, TSLOTS[i]):
            appts.append((datetime.combine(slot_date(i, k), datetime.min.time()).replace(hour=10),
                          "training", "missed", None))
    if 9 <= i <= 16:    # one extra missed, mid-programme
        appts.append((datetime.combine(slot_date(i, 3) + timedelta(days=1), datetime.min.time()).replace(hour=14),
                      "training", "missed", None))
    if i <= 12:         # one cancelled
        appts.append((datetime.combine(slot_date(i, 2) + timedelta(days=1), datetime.min.time()).replace(hour=14),
                      "training", "cancelled", None))
    last_slot_date = slot_date(i, TSLOTS[i] - 1)
    n_future = 1 if i in (2, 6, 10, 15) else 2
    for f in range(n_future):
        appts.append((datetime.combine(last_slot_date + timedelta(days=4 + 3 * f), datetime.min.time()).replace(hour=10),
                      "training", "scheduled", None))
    appts.sort(key=lambda a: a[0])
    appt_id = {}
    rows = []
    for aid, (dt, typ, st, tag) in enumerate(appts, start=1):
        if tag is not None:
            appt_id[tag if isinstance(tag, str) else tag[1]] = aid
        rows.append(f"    ({aid}, {q(dt)}, {q(typ)}, {q(st)})")
    add(f"INSERT INTO {schema}.appointments (appt_id, appt_datetime, appt_type, appt_status) VALUES\n"
        + ",\n".join(rows) + ";")
    counts["appointments"] += len(appts)
    for dt, typ, st, tag in appts:
        CSV["appointments"].append([pid, dt.strftime("%Y-%m-%d %H:%M:%S"), typ, st])

    # ---------- sessions + resistance ----------
    sess_rows, res_rows = [], []
    for k in range(n_sess):
        sid = k + 1
        sdate = slot_date(i, k)
        all_session_dates.append(sdate)
        presc = 25 if (i == 12 and sdate >= date(2026, 10, 5)) else float(active_aer["dur"]) if i != 12 else 20
        presc = float(presc)
        inz, below, above = round(presc * 0.70, 1), round(presc * 0.15, 1), round(presc * 0.15, 1)
        effort = random.choice([6, 6, 7])
        pain, ploc, req = random.choice([0, 0, 1, 2, 3]), None, None
        done = presc
        from_end = n_sess - 1 - k           # 0 = newest session
        if i == 1 and from_end <= 2:        # too easy: >=40% below zone, 3 sessions
            below, inz, above, effort = round(presc * 0.45, 1), round(presc * 0.45, 1), round(presc * 0.10, 1), 4
        if i == 2 and from_end <= 1:        # too hard: >=30% above + effort>=8, 2 sessions
            above, inz, below, effort = round(presc * 0.35, 1), round(presc * 0.55, 1), round(presc * 0.10, 1), 8 + (from_end == 0)
        if i == 3 and from_end <= 2:        # ready for longer: >=90% in zone, effort<=5
            inz, below, above, effort = round(presc * 0.95, 1), round(presc * 0.05, 1), 0.0, [5, 4, 4][from_end]
        if i == 4 and from_end == 0:        # safety pain
            pain, ploc, done = 6, "right shoulder", 17.0
            inz, below, above = 12.0, 3.0, 2.0
        if i == 6 and from_end == 0:        # participant request
            req = "Can we try the recumbent bike next week?"
        if pain and ploc is None:
            ploc = random.choice(["lower back", "left knee", "right hip", "neck"])
        if pain > 0 and not (i == 4 and from_end == 0):
            pain = min(pain, 3)
        zone_mid = (active_aer["lo"] + active_aer["hi"]) // 2
        avg_hr = zone_mid + (6 if below > presc * 0.4 else -4 if above > presc * 0.3 else 0)
        peak = active_aer["hi"] + random.randint(2, 12)
        equip = active_aer["ex"]
        sess_rows.append("    (" + ", ".join(q(x) for x in [
            sid, sdate, equip, done, presc, avg_hr, peak, inz, below, above, effort, pain, ploc, req]) + ")")
        counts["sessions"] += 1
        CSV["sessions"].append([pid, sdate, equip, done, presc, avg_hr, peak, inz, below, above, effort, pain, ploc, req])

        for cat, ex in RES:
            d = active_res[ex]
            nsets = 2
            for s in range(1, nsets + 1):
                if i == 7 and ex == "Seated Row":
                    reps, form = 20, 1
                else:
                    reps = 10 if ex == "Plank" else 4 if ex == "Farmer's Carry" else random.choice([10, 10, 12, 12, 15, 16])
                    form = 1 if random.random() > 0.08 else 0
                res_rows.append(f"    ({sid}, {q(cat)}, {q(ex)}, {s}, {reps}, {q(d.get('load'))}, {form})")
                counts["resistance"] += 1
                CSV["resistance"].append([pid, sdate, cat, ex, s, reps, d.get("load"), form])

    add(f"INSERT INTO {schema}.sessions (session_id, session_date, equipment, minutes_done, prescribed_min, "
        f"avg_hr, peak_hr, min_in_zone, min_below_zone, min_above_zone, effort, pain, pain_location, "
        f"participant_request) VALUES\n" + ",\n".join(sess_rows) + ";")
    add(f"INSERT INTO {schema}.resistance (session_id, category, exercise, set_num, reps_completed, load_kg, form_ok) "
        f"VALUES\n" + ",\n".join(res_rows) + ";")

    # ---------- other patient info ----------
    add(f"INSERT INTO {schema}.emergency_contacts (name, relationship, phone) VALUES "
        f"({q(FIRST[(i + 5) % 18] + ' ' + last)}, {q(random.choice(['spouse', 'daughter', 'son', 'sibling']))}, "
        f"{q('519-555-' + str(200 + i).zfill(4))});")
    cond = [CONDITIONS[i % 9], CONDITIONS[(i * 3 + 1) % 9]]
    if cond[0] == cond[1]:
        cond = cond[:1]
    cr = ", ".join(f"({q(n)}, {q(date(2015 + (i + j) % 10, 1 + (i * 2 + j) % 12, 10))}, {q(s)})"
                   for j, (n, s) in enumerate(cond))
    add(f"INSERT INTO {schema}.conditions (condition_name, date_diagnosed, status) VALUES {cr};")
    meds = []
    if i % 3 == 0:
        meds.append((BETA[0], BETA[1], True))
    meds.append((*OTHER_MEDS[i % len(OTHER_MEDS)], False))
    mr = ", ".join(f"({q(n)}, {q(dz)}, {q(date(2022, 1 + i % 12, 1))}, {q(h)})" for n, dz, h in meds)
    add(f"INSERT INTO {schema}.medications (medication_name, dose, start_date, affects_heart_rate) VALUES {mr};")
    add(f"INSERT INTO {schema}.referrals (referring_doctor, referral_date, reason) VALUES "
        f"({q('Dr. ' + chr(65 + i % 20) + '. Example')}, {q(BASE - timedelta(days=30 + i))}, 'supervised exercise programme');")
    sys_bp = 118 + (i * 7) % 28
    add(f"INSERT INTO {schema}.assessments (appt_id, assessment_date, systolic_bp, diastolic_bp, height_cm, "
        f"weight_kg, walk_test_m) VALUES ({appt_id['intake']}, {q(intake_dt.date())}, {sys_bp}, "
        f"{68 + (i * 3) % 18}, {160 + (i * 5) % 28}, {62 + (i * 4) % 35}, {300 + (i * 17) % 220});")
    # two staff notes, tied to attended training appointments
    note_rows = []
    for j, kk in enumerate([1, 3]):
        if kk < n_sess:
            note_rows.append(f"({appt_id[kk]}, {1 + (i + j) % 4}, "
                             f"{q(STAFF[(i + j) % 4][2])}, {q(slot_date(i, kk))}, "
                             f"{q(random.choice(['Tolerated session well.', 'Reviewed technique; good form.', 'Discussed home exercise plan.', 'Mild fatigue reported, resolved with rest.']))})")
    add(f"INSERT INTO {schema}.staff_notes (appt_id, author_staff_id, author_role, note_date, note_text) VALUES "
        + ", ".join(note_rows) + ";")
    add("")

# sequences: explicit ids were used for appointments and sessions
add("-- Move the id counters past the explicit ids above, so new inserts do not collide")
add("DO $seq$\nDECLARE s TEXT;\nBEGIN\n    FOR s IN SELECT schema_name FROM public.participants LOOP\n"
    "        EXECUTE format('SELECT setval(pg_get_serial_sequence(''%I.appointments'', ''appt_id''), (SELECT max(appt_id) FROM %I.appointments))', s, s);\n"
    "        EXECUTE format('SELECT setval(pg_get_serial_sequence(''%I.sessions'', ''session_id''), (SELECT max(session_id) FROM %I.sessions))', s, s);\n"
    "    END LOOP;\nEND\n$seq$;")
add("")
add("COMMIT;")
add("")
add(f"-- as_of_date (latest session) = {max(all_session_dates)}")

os.makedirs(os.path.dirname(OUT_SQL), exist_ok=True)
os.makedirs(os.path.dirname(OUT_CAT), exist_ok=True)
with open(OUT_SQL, "w", newline="\n") as f:
    f.write("\n".join(lines))
with open(OUT_CAT, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["category", "exercise"])
    w.writerows(CATALOG)

CSV_DIR = os.path.join("out", "demo_csv")
os.makedirs(CSV_DIR, exist_ok=True)
for name, rows in CSV.items():
    with open(os.path.join(CSV_DIR, name + ".csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEAD[name])
        for r in rows:
            w.writerow(["" if v is None else v for v in r])

print(counts)
assert counts["participants"] == 18
print("latest session date (as_of_date):", max(all_session_dates))