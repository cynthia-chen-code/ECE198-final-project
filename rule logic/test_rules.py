"""
- each check will print pass or fail and script stops at first fail


HOW DOES FAKE DATA WORK: 
- The rules only read attributes like session.pain or dose.load_kg. 
- Theydon't care whether the object came from PostgreSQL

WHAT GOOD TESTS CHECK
    For each rule: (1) it FIRES when it should, with the right numbers, and
    (2) it STAYS QUIET in the near-miss cases (one session short, effort
"""

import os
import tempfile                                 # makes a throwaway folder for a fake CSV file
from datetime import date, datetime, timedelta
from decimal import Decimal                     # real NUMERIC columns arrive as Decimal, so we mimic that
from types import SimpleNamespace as FakeRow    # renamed so the tests read clearly

import rulemaking as rules       # your original file; "as rules" lets tests say rules.r1_...
import reasons                   # spec 4.2 reason text


#================
# FAKE DATA TESTING
#===================

# A participant with HRR = 180 - 60 = 120, so the heart-rate shift is 5% * 120 = 6 bpm.
fake_participant = FakeRow(participant_id="P999", max_hr=180, resting_hr=60)

# An aerobic dose: zone 100-120 bpm, 20 minutes.
fake_aerobic_dose = FakeRow(
    dose_id="A1",
    intensity_low_bpm=100,
    intensity_high_bpm=120,
    duration_min=Decimal("20"),
)

FIRST_SESSION_DATE = date(2026, 9, 1)


def make_fake_session(days_after_start, **overrides):
    #builds a fake row from sessions, describes a nromal one
    #... where no rule fires
    #... each test only ovverrides field it cares for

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
            resistance_sets=[],                     # no strength sets unless a test adds some
        )

    
    session_fields.update(overrides)            # replace defaults with the test's values
    return FakeRow(**session_fields)

def newest_first(session_list):
    #Sort sessions newest-first, the same order run_rules.py fetches them in."""
    return sorted(session_list, key=lambda session: session.session_date, reverse=True)


def make_fake_sets(exercise_name, load_kg, reps=20, form_ok=1, number_of_sets=3):
    #build fake rows from the `resistance` table (one row per set)."""
    return [
        FakeRow(exercise=exercise_name, load_kg=Decimal(str(load_kg)),
                reps_completed=reps, form_ok=form_ok, set_num=set_index + 1)
        for set_index in range(number_of_sets)
    ]


def make_fake_appointment(days_after_oct_1, status):
    #build one fake row from `appointments`."""
    return FakeRow(appt_status=status,
                   appt_datetime=datetime(2026, 10, 1) + timedelta(days=days_after_oct_1))


def check(test_description, condition_is_true):
    #print PASS/FAIL. assert stops the script immediately on a FAIL."""
    print(("PASS  " if condition_is_true else "FAIL  ") + test_description)
    assert condition_is_true, test_description


# TESTING RULE 1 Aeorbic too easy

too_easy_sessions = newest_first(
    [make_fake_session(day, min_below_zone=Decimal("9")) for day in range(3)]   # 9/20 = 45% below
)
result = rules.r1_aerobic_too_easy(too_easy_sessions, fake_aerobic_dose, fake_participant)
check("R-1 fires and raises low bpm 100 -> 106",
      result is not None and result["proposed_change"]["intensity_low_bpm"]["to"] == 106)

# Only 2 of the last 3 sessions were too easy -> should NOT fire.
one_normal_session = too_easy_sessions[:2] + [make_fake_session(-1)]
check("R-1 needs ALL 3 sessions to qualify",
      rules.r1_aerobic_too_easy(one_normal_session, fake_aerobic_dose, fake_participant) is None)

# prescribed_min = 0 would be a divide-by-zero without safe_ratio().
zero_prescribed_sessions = [make_fake_session(day, prescribed_min=0) for day in range(3)]
check("R-1 handles prescribed_min = 0 without crashing",
      rules.r1_aerobic_too_easy(zero_prescribed_sessions, fake_aerobic_dose, fake_participant) is None)


# TESTING RULE 2 Aerobic too hard
too_hard_sessions = newest_first(
    [make_fake_session(day, min_above_zone=Decimal("7"), effort=8) for day in range(2)]  # 35% above
)
result = rules.r2_aerobic_too_hard(too_hard_sessions, fake_aerobic_dose, fake_participant)
check("R-2 fires and lowers high bpm 120 -> 114",
      result is not None and result["proposed_change"]["intensity_high_bpm"]["to"] == 114)

effort_too_low = [make_fake_session(1, min_above_zone=7, effort=7), too_hard_sessions[1]]
check("R-2 needs effort >= 8 too",
      rules.r2_aerobic_too_hard(effort_too_low, fake_aerobic_dose, fake_participant) is None)

#TESTING RULE 3 - Aerobic Progress
too_hard_sessions = newest_first(
    [make_fake_session(day, min_above_zone=Decimal("7"), effort=8) for day in range(2)]  # 35% above
)
result = rules.r2_aerobic_too_hard(too_hard_sessions, fake_aerobic_dose, fake_participant)
check("R-2 fires and lowers high bpm 120 -> 114",
      result is not None and result["proposed_change"]["intensity_high_bpm"]["to"] == 114)

effort_too_low = [make_fake_session(1, min_above_zone=7, effort=7), too_hard_sessions[1]]
check("R-2 needs effort >= 8 too",
      rules.r2_aerobic_too_hard(effort_too_low, fake_aerobic_dose, fake_participant) is None)


# RULE 4 Safety Pain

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


#RULE 5 Participant request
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

#Rule 6 Missed Sessions
four_missed = [make_fake_appointment(day, "missed") for day in (9, 7, 5, 3)]   # newest first
check("R-6 fires when the last 4 were all missed",
      rules.r6_missed_sessions(four_missed) is not None)

three_missed_one_attended = four_missed[:3] + [make_fake_appointment(1, "attended")]
check("R-6 does not fire if one of the 4 was attended",
      rules.r6_missed_sessions(three_missed_one_attended) is None)

check("R-6 needs at least 4 appointments",
      rules.r6_missed_sessions(four_missed[:3]) is None)

#=========
#RULE 7
#=========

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

#======
#RULE 8
#=======

fake_catalog_path = os.path.join(tempfile.mkdtemp(), "exercise_catalog.csv")
with open(fake_catalog_path, "w") as catalog_file:
    catalog_file.write("Category,Exercise\n"
                       "Push,Chest Press\n"
                       "Push,Incline Press\n"
                       "Core,Plank\n"
                       "Core,Dead Bug\n")
fake_catalog = rules.load_exercise_catalog(fake_catalog_path)

twelve_sessions = newest_first([make_fake_session(day) for day in range(12)])
result = rules.r8_new_exercises(twelve_sessions, [chest_press_dose, plank_dose], fake_catalog)

# Turn the list of swaps into a dict keyed by category for easy checking.
swaps_by_category = {}
if result is not None:
    swaps_by_category = {swap["category"]: swap for swap in result["proposed_change"]["swaps"]}

check("R-8 fires at 12 sessions with a NEW exercise for each category",
      swaps_by_category.get("Push", {}).get("to_exercise") == "Incline Press"
      and swaps_by_category.get("Core", {}).get("to_exercise") == "Dead Bug")

check("R-8 starting load = 60% rounded to 0.5 kg (12.5 -> 7.5)",
      swaps_by_category["Push"]["to_load_kg"] == 7.5)

check("R-8 does not fire at only 11 sessions",
      rules.r8_new_exercises(twelve_sessions[:11], [chest_press_dose, plank_dose], fake_catalog) is None)



#Completely normal patient should recieve no suggestions
normal_sessions = newest_first([make_fake_session(day) for day in range(5)])
check("a normal patient gets no suggestions",
      rules.evaluate_patient(fake_participant, normal_sessions, [], fake_aerobic_dose,
                             [chest_press_dose], fake_catalog) == [])

print("\nAll tests passed.")
