"""
Tests for the rules engine. No database needed: the rules only read attributes
like session.pain or dose.load_kg, so plain fake rows work.
Each check prints PASS/FAIL and the script stops at the first FAIL.

Good tests check, for each rule: (1) it FIRES with the right numbers, and
(2) it STAYS QUIET in near-miss cases.
"""

import os
import tempfile
from datetime import date, datetime, timedelta
from decimal import Decimal                     # NUMERIC columns arrive as Decimal
from types import SimpleNamespace as FakeRow

from . import rulemaking as rules
from . import reasons


# ================== FAKE DATA ==================

# HRR = 180 - 60 = 120, so the heart-rate shift is 5% * 120 = 6 bpm.
fake_participant = FakeRow(participant_id="P999", max_hr=180, resting_hr=60)

# Aerobic dose: zone 100-120 bpm, 20 minutes.
fake_aerobic_dose = FakeRow(
    dose_id="A1", intensity_low_bpm=100, intensity_high_bpm=120,
    duration_min=Decimal("20"),
)

FIRST_SESSION_DATE = date(2026, 9, 1)


def make_fake_session(days_after_start, **overrides):
    """A normal session where no rule fires; each test overrides what it needs."""
    session_fields = dict(
        session_date=FIRST_SESSION_DATE + timedelta(days=days_after_start),
        prescribed_min=Decimal("20"),
        minutes_done=Decimal("20"),
        min_in_zone=Decimal("14"),
        min_below_zone=Decimal("3"),
        min_above_zone=Decimal("3"),
        effort=6,
        pain=0,
        pain_location=None,
        participant_request=None,
        resistance_sets=[],
    )
    session_fields.update(overrides)
    return FakeRow(**session_fields)


def newest_first(session_list):
    return sorted(session_list, key=lambda session: session.session_date, reverse=True)


def make_fake_sets(exercise_name, load_kg, reps=20, form_ok=1, number_of_sets=3):
    return [
        FakeRow(exercise=exercise_name, load_kg=Decimal(str(load_kg)),
                reps_completed=reps, form_ok=form_ok, set_num=set_index + 1)
        for set_index in range(number_of_sets)
    ]


def make_fake_appointment(days_after_oct_1, status):
    return FakeRow(appt_status=status,
                   appt_datetime=datetime(2026, 10, 1) + timedelta(days=days_after_oct_1))


def check(test_description, condition_is_true):
    print(("PASS  " if condition_is_true else "FAIL  ") + test_description)
    assert condition_is_true, test_description


# ================== RULE 1: aerobic too easy ==================

too_easy_sessions = newest_first(
    [make_fake_session(day, min_below_zone=Decimal("9")) for day in range(3)]   # 45% below
)
result_r1 = rules.r1_aerobic_too_easy(too_easy_sessions, fake_aerobic_dose, fake_participant)
check("R-1 fires and raises low bpm 100 -> 106",
      result_r1 is not None and result_r1["proposed_change"]["intensity_low_bpm"]["to"] == 106)

one_normal_session = too_easy_sessions[:2] + [make_fake_session(-1)]
check("R-1 needs ALL 3 sessions to qualify",
      rules.r1_aerobic_too_easy(one_normal_session, fake_aerobic_dose, fake_participant) is None)

zero_prescribed_sessions = [make_fake_session(day, prescribed_min=0) for day in range(3)]
check("R-1 handles prescribed_min = 0 without crashing",
      rules.r1_aerobic_too_easy(zero_prescribed_sessions, fake_aerobic_dose, fake_participant) is None)


# ================== RULE 2: aerobic too hard ==================

too_hard_sessions = newest_first(
    [make_fake_session(day, min_above_zone=Decimal("7"), effort=8) for day in range(2)]  # 35% above
)
result = rules.r2_aerobic_too_hard(too_hard_sessions, fake_aerobic_dose, fake_participant)
check("R-2 fires and lowers high bpm 120 -> 114",
      result is not None and result["proposed_change"]["intensity_high_bpm"]["to"] == 114)

effort_too_low = [make_fake_session(1, min_above_zone=7, effort=7), too_hard_sessions[1]]
check("R-2 needs effort >= 8 too",
      rules.r2_aerobic_too_hard(effort_too_low, fake_aerobic_dose, fake_participant) is None)


# ================== RULE 3: aerobic progress ==================

progress_sessions = newest_first(
    [make_fake_session(day, min_in_zone=Decimal("19"), effort=4) for day in range(3)]   # 95% in zone
)
result = rules.r3_aerobic_progress(progress_sessions, fake_aerobic_dose)
check("R-3 fires and increases duration 20 -> 25",
      result is not None and result["proposed_change"]["duration_min"] == {"from": 20.0, "to": 25.0})

hard_effort = [make_fake_session(3, min_in_zone=Decimal("19"), effort=6)] + progress_sessions[1:]
check("R-3 needs effort <= 5 in every session",
      rules.r3_aerobic_progress(hard_effort, fake_aerobic_dose) is None)

at_maximum = FakeRow(dose_id="A2", intensity_low_bpm=100, intensity_high_bpm=120,
                     duration_min=Decimal("30"))
check("R-3 does nothing when duration is already 30",
      rules.r3_aerobic_progress(progress_sessions, at_maximum) is None)

near_maximum = FakeRow(dose_id="A3", intensity_low_bpm=100, intensity_high_bpm=120,
                       duration_min=Decimal("28"))
check("R-3 caps at 30 (28 -> 30)",
      rules.r3_aerobic_progress(progress_sessions, near_maximum)
      ["proposed_change"]["duration_min"]["to"] == 30.0)


# ================== RULE 4: safety pain ==================

painful_history = [
    make_fake_session(2),                                         # newest: fine
    make_fake_session(1, pain=6, pain_location="left knee",       # 2nd newest: painful
                      minutes_done=Decimal("12")),
]
result = rules.r4_safety_pain(painful_history)
check("R-4 reason names pain level, location and minutes",
      result is not None
      and "6/10" in result["reason"]
      and "left knee" in result["reason"]
      and "12 min" in result["reason"])

pain_three_sessions_ago = [make_fake_session(3), make_fake_session(2), make_fake_session(1, pain=9)]
check("R-4 ignores pain older than the last 2 sessions",
      rules.r4_safety_pain(pain_three_sessions_ago) is None)


# ================== RULE 5: participant request ==================

request_history = [
    make_fake_session(2, participant_request="Can we try the recumbent bike?"),
    make_fake_session(1),
]
result = rules.r5_participant_request(request_history)
check("R-5 fires and quotes the request word for word",
      result is not None and "Can we try the recumbent bike?" in result["reason"])

blank_requests = [make_fake_session(2, participant_request="   "), make_fake_session(1)]
check("R-5 ignores whitespace-only requests",
      rules.r5_participant_request(blank_requests) is None)

old_request = [make_fake_session(3), make_fake_session(2),
               make_fake_session(1, participant_request="Too old")]
check("R-5 ignores requests older than the last 2 sessions",
      rules.r5_participant_request(old_request) is None)


# ================== RULE 6: missed sessions ==================

four_missed = [make_fake_appointment(day, "missed") for day in (9, 7, 5, 3)]   # newest first
check("R-6 fires when the last 4 were all missed",
      rules.r6_missed_sessions(four_missed) is not None)

three_missed_one_attended = four_missed[:3] + [make_fake_appointment(1, "attended")]
check("R-6 does not fire if one of the 4 was attended",
      rules.r6_missed_sessions(three_missed_one_attended) is None)

check("R-6 needs at least 4 appointments",
      rules.r6_missed_sessions(four_missed[:3]) is None)


# ================== RULE 7: load progression ==================

chest_press_dose = FakeRow(dose_id="R1", category="Push", exercise="Chest Press",
                           load_kg=Decimal("12.5"), created_date=FIRST_SESSION_DATE)
plank_dose = FakeRow(dose_id="R2", category="Core", exercise="Plank",
                     load_kg=Decimal("5"), created_date=FIRST_SESSION_DATE)

perfect_strength_sessions = newest_first([
    make_fake_session(day, resistance_sets=make_fake_sets("Chest Press", 12.5)
                                           + make_fake_sets("Plank", 5))
    for day in range(2)
])
load_results = rules.r7_load_progression(perfect_strength_sessions, [chest_press_dose, plank_dose])
check("R-7 chest press 12.5 -> 15 kg, and Core (plank) is skipped",
      len(load_results) == 1
      and load_results[0]["proposed_change"]["load_kg"] == {"from": 12.5, "to": 15.0})

light_row_dose = FakeRow(dose_id="R3", category="Pull", exercise="Row",
                         load_kg=8, created_date=FIRST_SESSION_DATE)
light_row_sessions = newest_first(
    [make_fake_session(day, resistance_sets=make_fake_sets("Row", 8)) for day in range(2)]
)
check("R-7 loads under 10 kg get +3.5 (8 -> 11.5)",
      rules.r7_load_progression(light_row_sessions, [light_row_dose])
      [0]["proposed_change"]["load_kg"]["to"] == 11.5)

one_session_19_reps = [make_fake_session(1, resistance_sets=make_fake_sets("Chest Press", 12.5, reps=19)),
                       perfect_strength_sessions[1]]
check("R-7 does not fire if any set has only 19 reps",
      rules.r7_load_progression(one_session_19_reps, [chest_press_dose]) == [])

different_loads = [make_fake_session(1, resistance_sets=make_fake_sets("Chest Press", 15)),
                   perfect_strength_sessions[1]]
check("R-7 does not fire if the two sessions used different loads",
      rules.r7_load_progression(different_loads, [chest_press_dose]) == [])


# ================== RULE 8: new exercises ==================

fake_catalog_path = os.path.join(tempfile.mkdtemp(), "exercise_catalog.csv")
with open(fake_catalog_path, "w") as catalog_file:
    catalog_file.write("Category,Exercise\n"
                       "Push,Chest Press\n"
                       "Push,Incline Press\n"
                       "Core,Plank\n"
                       "Core,Dead Bug\n")
fake_catalog = rules.load_exercise_catalog(fake_catalog_path)

twelve_sessions = newest_first([make_fake_session(day) for day in range(12)])
result_r8 = rules.r8_new_exercises(twelve_sessions, [chest_press_dose, plank_dose], fake_catalog)

swaps_by_category = {}
if result_r8 is not None:
    swaps_by_category = {swap["category"]: swap for swap in result_r8["proposed_change"]["swaps"]}

check("R-8 fires at 12 sessions with a NEW exercise for each category",
      swaps_by_category.get("Push", {}).get("to_exercise") == "Incline Press"
      and swaps_by_category.get("Core", {}).get("to_exercise") == "Dead Bug")

check("R-8 starting load = 60% rounded to 0.5 kg (12.5 -> 7.5)",
      swaps_by_category["Push"]["to_load_kg"] == 7.5)

check("R-8 does not fire at only 11 sessions",
      rules.r8_new_exercises(twelve_sessions[:11], [chest_press_dose, plank_dose], fake_catalog) is None)


# ================== REASON TEXT (reasons.py) ==================

patient_data = {
    "participant": fake_participant,
    "sessions": too_easy_sessions,
    "appointments": [],
    "aerobic_dose": fake_aerobic_dose,
    "resistance_doses": [],
}
r1_text = reasons.reason_r1_aerobic_too_easy(result_r1, patient_data)
check("R-1 reason names the patient, sessions and old zone",
      "P999" in r1_text
      and "In the last 3 sessions" in r1_text
      and "100\u2013120 bpm" in r1_text
      and "106\u2013126 bpm" in r1_text)
check("R-1 reason shows the threshold",
      "at least 40%" in r1_text)

pain_text = reasons.reason_r4_safety_pain(
    rules.r4_safety_pain(painful_history),
    {"participant": fake_participant, "sessions": painful_history, "appointments": []})
check("R-4 reason names pain, location and date",
      "6/10" in pain_text and "left knee" in pain_text)

check("every rule has a reason builder",
      set(reasons.REASON_BUILDERS) == {
          "aerobic_too_easy", "aerobic_too_hard", "aerobic_progress", "safety_pain",
          "participant_request", "missed_sessions", "load_progression", "new_exercises"})


# ================== NORMAL PATIENT ==================

normal_sessions = newest_first([make_fake_session(day) for day in range(5)])
check("a normal patient gets no suggestions",
      rules.evaluate_patient(fake_participant, normal_sessions, [], fake_aerobic_dose,
                             [chest_press_dose], fake_catalog) == [])

print("\nAll tests passed.")
