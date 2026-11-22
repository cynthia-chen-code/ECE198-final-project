"""
Every rule contains a python project

input = data that run_rules.py already pulled out of PostgresSQL
output = a suggestion dictionary 

WHAT THIE FILE DOES: 

-- looks at patient recent excericse history + decides if staff should be told something
-- each decision is called a SUGGESTION. A human staff can later approve or reject is so rules never change a dose by themselves

THE DATA EACH RULE RECEIVES (all fetched by run_rules.py)
    patient_sessions      list of rows from the `sessions` table, NEWEST FIRST,
                          only sessions on/before as_of_date()
    past_appointments     rows from `appointments` with status attended/missed,
                          NEWEST FIRST, on/before as_of_date()
    aerobic_dose          the single active row in `doses` with doses_type='aerobic'
    resistance_doses      all active rows in `doses` with doses_type='resistance'
    participant           the row from `public.participants` (has max_hr, resting_hr)
    exercise_catalog      rows read from data/reference/exercise_catalog.csv

"""

import csv 
import math 

# =============================================================================
# THRESHOLDS FROM THE SPEC TABLE
# -----------------------------------------------------------------------------


# --- RULE 1: Aerobic_too_easy

TOO_EASY_SESSIONS_TO_CHECK = 3 #looking at last 3 sessions
TOO_EASY_MIN_BELOW_ZONE_RATIO = 0.40 # >=40% of presecribed minutes spent BELOW zone


# --- RULE 2: Aerobic_too_hard

TOO_HARD_SESSIONS_TO_CHECK = 2          # checks last 2 sessions
TOO_HARD_MIN_ABOVE_ZONE_RATIO = 0.30    # >= 30% of prescribed minutes spent ABOVE the zone
TOO_HARD_MIN_EFFORT = 8                 # AND the participant rated effort 8/10 or higher

# --- RULE 1 and 2: How far to move away from heart-rate zone
# The heartrate reserve is that gap between someones resting heart rate and maximum
# need HRR to suggest how much to move target heartrate/excercise zone 

HEART_RATE_RESERVE_FRACTION = 0.05      # shift = 5% of (max_hr - resting_hr)

# --- RULE 3 Aerobic Progress
# rules to check is a patient is read for a longer cardio session
# f the patient stayed in their heart-rate zone almost the whole time in each of their last 3 sessions...
# ... and it felt easy, make their sessions 5 minutes longer, up to a maximum of 30

PROGRESS_SESSIONS_TO_CHECK = 3          # look at the last 3 sessions (every session must pass)
PROGRESS_MIN_IN_ZONE_RATIO = 0.90       # >= 90% of prescribed minutes spent IN the zone
PROGRESS_MAX_EFFORT = 5                 # patient rated effort was 5/10 or lower (the excercise dosage felt eas)
DURATION_INCREASE_MINUTES = 5           # add 5 minutes to the dose...
DURATION_MAXIMUM_MINUTES = 30           # ...but never go past 30 minutes (rule does nothing at 30)

# --- RULE 4 Safety Pain
PAIN_SESSIONS_TO_CHECK = 2              # look at the last 2 sessions
PAIN_FLAG_THRESHOLD = 5                 # pain 5/10 or higher in EITHER session -> flag

# --- RULE 5 Participant_Request
REQUEST_SESSIONS_TO_CHECK = 2           # look at the last 2 sessions

# --- Rule 6 Missed_Sessions 
MISSED_APPOINTMENTS_TO_CHECK = 4        # last 4 attended/missed appointments all missed -> flag

# --- RULE 7 load_progression
LOAD_PROGRESSION_SESSIONS_TO_CHECK = 2  # the exercise's last 2 sessions
TARGET_REPS_PER_SET = 20                # every set must reach 20 reps
LOAD_INCREASE_KG = 2.5                  # normal increase: +2.5 kg
LIGHT_LOAD_LIMIT_KG = 10                # if the current load is UNDER 10 kg...
LIGHT_LOAD_BONUS_KG = 1                 # ...add an extra +1 kg (so +3.5 kg total)
EXCLUDED_LOAD_CATEGORY = "Core"         # Core exercises never get load increases

# --- RULE 8 new_exercises ---
SESSIONS_BEFORE_NEW_EXERCISES = 12      # 12+ sessions on the same exercises -> rotate them
NEW_EXERCISE_LOAD_FRACTION = 0.60       # new exercise starts at 60% of the old load

#=================================================================
# HELPER FUNCTIONS
#=================================================================

def to_float(database_value):
    """
- Converting a value from a database into a Python float or None
- We dont want NULL in SQL to come in as None
- We need numeric columns to arrive as Decimal 
- Converting everything once here helps prevent problems 

    """

    if database_value is None: 
        return None
    return float(database_value) #converts values to float

def safe_ratio(part_minutes, whole_minutes): 

    """
    - protects against edges cases like Null value
    - protects against when imnutes is 0 
    
    """

    part_minutes = to_float(part_minutes)
    whole_minutes = to_float(whole_minutes)
    if part_minutes is None or not whole_minutes:   # `not 0.0` and `not None` are both True
        return None
    return part_minutes / whole_minutes


def names_match(first_name, second_name):
#comparing two excercise category names while  ignoring letters and spaces at end

    return (first_name or "").strip().lower() == (second_name or "").strip().lower()


def round_to_nearest_half_kg(weight_kg):
        return math.floor(weight_kg * 2 + 0.5) / 2

def heart_rate_shift_bpm(participant):
    """
    how many beats per minute to move the heartrate zone up or down (RULE 1 or RULE 2)

    heart rate reserve (HRR) = max_hr - resting_hr
        shift                    = 5% of HRR, rounded to a whole bpm

    Example: max_hr 180, resting_hr 60 -> HRR 120 -> shift 6 bpm.
    Both values come from the public.participants table.
    Returns None if either is missing, which makes the rule skip.

    """

    if participant.max_hr is None or participant.resting_hr is None:
        return None
    heart_rate_reserve = participant.max_hr - participant.resting_hr
    return round(HEART_RATE_RESERVE_FRACTION * heart_rate_reserve)

def build_suggestion(rule_name, reason, suggestion_text,
                     target_dose_id=None, proposed_change=None):
     """
     package a rule's result into the dictionary shape in run_rules.py
     keys must match column names in suggestion table
     flag the RULE 4, 5, 6 as NONE since they dont change patient dosage
     """

     return {
        "rule_name": rule_name,
        "reason": reason,
        "suggestion": suggestion_text,
        "target_dose_id": target_dose_id,
        "proposed_change": proposed_change,
    }

#==================================================
# RULE 1 Aerobic_too_easy
#==================================================
# Spec:   Last 3 sessions: min_below_zone / prescribed_min >= 0.40 in EACH.
# Action: Raise BOTH the low and high bpm by 5% of heart rate reserve.
# Idea:   If the participant keeps spending lots of time below their target
#         heart rate, the target zone is too easy for them.
# =============================================================================

def r1_aerobic_too_easy(patient_sessions, aerobic_dose, participant):
    # patient_sessions is newest-first, so the first 3 items are the most recent 3.
    recent_sessions = patient_sessions[:TOO_EASY_SESSIONS_TO_CHECK]

    # Edge cases: a brand-new patient may have fewer than 3 sessions,
    # or may have no aerobic dose at all. Either way, nothing to check.
    if len(recent_sessions) < TOO_EASY_SESSIONS_TO_CHECK or aerobic_dose is None:
        return None

    # "In EACH" session: as soon as ONE session doesn't qualify, stop.
    for session in recent_sessions:
        below_zone_ratio = safe_ratio(session.min_below_zone, session.prescribed_min)
        if below_zone_ratio is None or below_zone_ratio < TOO_EASY_MIN_BELOW_ZONE_RATIO:
            return None


# All 3 sessions qualified, so work out the new heart-rate zone.
    shift_bpm = heart_rate_shift_bpm(participant)
    current_low_bpm = aerobic_dose.intensity_low_bpm
    current_high_bpm = aerobic_dose.intensity_high_bpm

    # Edge case: can't move a zone if we don't know where it is or how far to move it.
    if shift_bpm is None or current_low_bpm is None or current_high_bpm is None:
        return None

    new_low_bpm = current_low_bpm + shift_bpm      # zone moves UP
    new_high_bpm = current_high_bpm + shift_bpm

    return build_suggestion(
            rule_name="aerobic_too_easy",
            reason=(f"Last {TOO_EASY_SESSIONS_TO_CHECK} sessions each had at least "
                    f"{TOO_EASY_MIN_BELOW_ZONE_RATIO:.0%} of prescribed minutes below the zone."),
            suggestion_text=(f"Raise intensity from {current_low_bpm}-{current_high_bpm} bpm "
                            f"to {new_low_bpm}-{new_high_bpm} bpm (+{shift_bpm} bpm)."),
            target_dose_id=aerobic_dose.dose_id,
            proposed_change={
                "intensity_low_bpm": {"from": current_low_bpm, "to": new_low_bpm},
                "intensity_high_bpm": {"from": current_high_bpm, "to": new_high_bpm},
            },
        )


#===============================
# RULE 2 aerobic too hard
#===============================
# Spec:   Last 2 sessions: min_above_zone / prescribed_min >= 0.30 AND effort >= 8.
# Action: Lower BOTH bpm values by the same shift as R-1.
# Idea:   Lots of time above the target zone AND the participant says it
#         feels very hard -> the zone is too demanding.
# =============================================================================

def r2_aerobic_too_hard(patient_sessions, aerobic_dose, participant):
    recent_sessions = patient_sessions[:TOO_HARD_SESSIONS_TO_CHECK]
    if len(recent_sessions) < TOO_HARD_SESSIONS_TO_CHECK or aerobic_dose is None:
        return None

    for session in recent_sessions:
        # Condition 1: enough time above the zone
        above_zone_ratio = safe_ratio(session.min_above_zone, session.prescribed_min)
        if above_zone_ratio is None or above_zone_ratio < TOO_HARD_MIN_ABOVE_ZONE_RATIO:
            return None
        # Condition 2: it also FELT hard (both conditions must be true)
        if session.effort is None or session.effort < TOO_HARD_MIN_EFFORT:
            return None

    shift_bpm = heart_rate_shift_bpm(participant)
    current_low_bpm = aerobic_dose.intensity_low_bpm
    current_high_bpm = aerobic_dose.intensity_high_bpm
    if shift_bpm is None or current_low_bpm is None or current_high_bpm is None:
        return None


    new_low_bpm = current_low_bpm - shift_bpm      # zone moves DOWN (opposite of R-1)
    new_high_bpm = current_high_bpm - shift_bpm

    return build_suggestion(
        rule_name="aerobic_too_hard",
        reason=(f"Last {TOO_HARD_SESSIONS_TO_CHECK} sessions each had at least "
                f"{TOO_HARD_MIN_ABOVE_ZONE_RATIO:.0%} of prescribed minutes above the zone "
                f"and effort of {TOO_HARD_MIN_EFFORT}/10 or more."),
        suggestion_text=(f"Lower intensity from {current_low_bpm}-{current_high_bpm} bpm "
                         f"to {new_low_bpm}-{new_high_bpm} bpm (-{shift_bpm} bpm)."),
        target_dose_id=aerobic_dose.dose_id,
        proposed_change={
            "intensity_low_bpm": {"from": current_low_bpm, "to": new_low_bpm},
            "intensity_high_bpm": {"from": current_high_bpm, "to": new_high_bpm},
        },
    )

#================================================
# RULE 3 - Aerobic Progress
#================================================
# Spec:   Last 3 sessions: min_in_zone >= 0.9 * prescribed_min AND effort <= 5.
# Action: duration_min + 5 (skip if already 30).
# Idea:   Staying in the zone almost the whole time while it feels easy
#         means the participant is ready for longer sessions.
# =============================================================================

def r3_aerobic_progress(patient_sessions, aerobic_dose):
    recent_sessions = patient_sessions[:PROGRESS_SESSIONS_TO_CHECK]
    if len(recent_sessions) < PROGRESS_SESSIONS_TO_CHECK or aerobic_dose is None:
        return None

    for session in recent_sessions:
        # Condition 1: at least 90% of prescribed minutes in the zone
        in_zone_ratio = safe_ratio(session.min_in_zone, session.prescribed_min)
        if in_zone_ratio is None or in_zone_ratio < PROGRESS_MIN_IN_ZONE_RATIO:
            return None
        # Condition 2: effort was low (5/10 or less)
        if session.effort is None or session.effort > PROGRESS_MAX_EFFORT:
            return None

    current_duration_minutes = to_float(aerobic_dose.duration_min)   # NUMERIC -> float

    # Edge cases: no duration recorded, or already at the 30-minute maximum.
    if current_duration_minutes is None or current_duration_minutes >= DURATION_MAXIMUM_MINUTES:
        return None

    # min() caps the result, e.g. 28 + 5 = 33 -> capped to 30.
    new_duration_minutes = min(current_duration_minutes + DURATION_INCREASE_MINUTES,
                               DURATION_MAXIMUM_MINUTES)



    return build_suggestion(
        rule_name="aerobic_progress",
        reason=(f"Last {PROGRESS_SESSIONS_TO_CHECK} sessions each had at least "
                f"{PROGRESS_MIN_IN_ZONE_RATIO:.0%} of prescribed minutes in the zone "
                f"with effort of {PROGRESS_MAX_EFFORT}/10 or less."),
        # The :g format prints 20.0 as "20" and 12.5 as "12.5" (no pointless ".0").
        suggestion_text=(f"Increase duration from {current_duration_minutes:g} "
                         f"to {new_duration_minutes:g} min."),
        target_dose_id=aerobic_dose.dose_id,
        proposed_change={
            "duration_min": {"from": current_duration_minutes, "to": new_duration_minutes},
        },
    )

#===================================
# RULE 4 Safety Pain
#===================================
#Spec:   pain >= 5 in EITHER of the last 2 sessions.
# Action: Flag only (no dose change). Reason names the pain, its location
#         and the minutes completed.
# =============================================================================

def r4_safety_pain(patient_sessions):
    recent_sessions = patient_sessions[:PAIN_SESSIONS_TO_CHECK]

    # List comprehension: keep only the sessions with high pain.
    # "pain is not None" comes first so we never compare None >= 5 (TypeError).
    painful_sessions = [
        session for session in recent_sessions
        if session.pain is not None and session.pain >= PAIN_FLAG_THRESHOLD
    ]

    # "EITHER" session: one painful session is enough. An empty list means no flag.
    if not painful_sessions:
        return None

    # Build one human-readable description per painful session.
    pain_descriptions = []
    for session in painful_sessions:
        pain_location = session.pain_location or "unspecified location"   # location may be blank
        minutes_completed = to_float(session.minutes_done)
        if minutes_completed is not None:
            minutes_text = f"{minutes_completed:g} min completed"
        else:
            minutes_text = "minutes not recorded"
        pain_descriptions.append(
            f"{session.session_date}: pain {session.pain}/10 at {pain_location}, {minutes_text}"
        )

    return build_suggestion(
        rule_name="safety_pain",
        reason="; ".join(pain_descriptions),     # joins the list into one string
        suggestion_text="Safety flag: review pain with the participant before the next session.",
        # no target_dose_id / proposed_change: this is a flag, not a dose change
    )


#=============================================
# RULE 5 Participant Request
#=============================================
# -----------------------------------------------------------------------------
# Spec:   Non-empty participant_request in EITHER of the last 2 sessions.
# Action: Flag. Reason quotes the request word for word.
# =============================================================================

def r5_participant_request(patient_sessions):
    recent_sessions = patient_sessions[:REQUEST_SESSIONS_TO_CHECK]
    quoted_requests = []

    for session in recent_sessions:
        # `or ""` turns None into "", and .strip() turns "   " into "".
        # So NULL, empty and whitespace-only requests all count as "no request".
        request_text = (session.participant_request or "").strip()
        if request_text:                       # a non-empty string is "truthy"
            quoted_requests.append(f'{session.session_date}: "{request_text}"')

    if not quoted_requests:
        return None

    return build_suggestion(
        rule_name="participant_request",
        reason="Participant asked: " + "; ".join(quoted_requests),
        suggestion_text="Flag: staff to respond to the participant's request.",
    )


#====================================
# Rule 6 Missed Sessions
#====================================
# Spec:   The last 4 appointments with status attended/missed are ALL missed.
#         Cancelled ones are ignored.
# Note:   run_rules.py already filtered past_appointments down to
#         attended/missed only, on/before as_of_date(), newest first.
# =============================================================================

def r6_missed_sessions(past_appointments):
    recent_appointments = past_appointments[:MISSED_APPOINTMENTS_TO_CHECK]

    # Fewer than 4 past appointments: not enough evidence to flag.
    if len(recent_appointments) < MISSED_APPOINTMENTS_TO_CHECK:
        return None

    # any(...) is True if AT LEAST ONE appointment wasn't missed -> no flag.
    if any(appointment.appt_status != "missed" for appointment in recent_appointments):
        return None

    # appt_datetime is a full timestamp; .date() keeps just the day for the message.
    missed_dates_text = ", ".join(
        str(appointment.appt_datetime.date()) for appointment in recent_appointments
    )

    return build_suggestion(
        rule_name="missed_sessions",
        reason=f"Missed the last {MISSED_APPOINTMENTS_TO_CHECK} appointments ({missed_dates_text}).",
        suggestion_text="Flag for follow-up: contact the participant.",
    )

#================================
# RULE 7 Load Progression
#================================
# Spec:   For each loaded exercise, in its last 2 sessions, every
#         set has 20 reps and form_ok = 1, all at the same load.
# Action: load_kg + 2.5 (+1 extra if the load is under 10 kg).
# Note:   "its last 2 sessions" = the last 2 sessions where such an
#         Sets are stored in the `resistance` table; each session row has a
#         .resistance_sets list (the SQLAlchemy relationship in models.py).
# =============================================================================

def r7_load_progression(patient_sessions, resistance_doses):
    load_suggestions = []

    for resistance_dose in resistance_doses:
        # Skip 1: Core exercises are excluded by the spec.
        if names_match(resistance_dose.category, EXCLUDED_LOAD_CATEGORY):
            continue
        # Skip 2: no load (None or 0) means it isn't a "loaded" exercise.
        if not to_float(resistance_dose.load_kg):
            continue

        # Go through sessions newest-first and collect this exercise's sets,
        # grouped by session, until we have its 2 most recent sessions.
        sets_by_session = []                    # e.g. [[set1, set2, set3], [set1, set2, set3]]
        for session in patient_sessions:
            sets_for_this_exercise = [
                resistance_set for resistance_set in session.resistance_sets
                if names_match(resistance_set.exercise, resistance_dose.exercise)
            ]
            if sets_for_this_exercise:          # this session included the exercise
                sets_by_session.append(sets_for_this_exercise)
            if len(sets_by_session) == LOAD_PROGRESSION_SESSIONS_TO_CHECK:
                break                           # have enough, stop looking further back

        # Edge case: exercise only done once so far.
        if len(sets_by_session) < LOAD_PROGRESSION_SESSIONS_TO_CHECK:
            continue

        # Flatten [[a, b], [c, d]] into [a, b, c, d] so we can check every set at once.
        all_recent_sets = [resistance_set for one_session in sets_by_session
                           for resistance_set in one_session]

        # Condition 1 and 2: EVERY set hit the target reps AND had good form.
        # all(...) is True only if the check passes for every single set.
        every_set_passed = all(
            (resistance_set.reps_completed or 0) >= TARGET_REPS_PER_SET
            and resistance_set.form_ok == 1
            for resistance_set in all_recent_sets
        )
        if not every_set_passed:
            continue

        # Condition 3: all sets at the SAME load.
        # A Python set {...} keeps only unique values, so one load -> size 1.
        loads_used_kg = {to_float(resistance_set.load_kg) for resistance_set in all_recent_sets}
        if len(loads_used_kg) != 1 or None in loads_used_kg:
            continue

        current_load_kg = loads_used_kg.pop()           # take the one value out of the set
        increase_kg = LOAD_INCREASE_KG
        if current_load_kg < LIGHT_LOAD_LIMIT_KG:       # light loads get the +1 kg bonus
            increase_kg += LIGHT_LOAD_BONUS_KG
        new_load_kg = current_load_kg + increase_kg     # e.g. 12.5 + 2.5 = 15.0

        load_suggestions.append(build_suggestion(
            rule_name="load_progression",
            reason=(f"{resistance_dose.exercise}: in its last {LOAD_PROGRESSION_SESSIONS_TO_CHECK} "
                    f"sessions every set reached {TARGET_REPS_PER_SET} reps with good form "
                    f"at {current_load_kg:g} kg."),
            suggestion_text=(f"Increase {resistance_dose.exercise} load from "
                             f"{current_load_kg:g} kg to {new_load_kg:g} kg."),
            target_dose_id=resistance_dose.dose_id,
            proposed_change={"load_kg": {"from": current_load_kg, "to": new_load_kg}},
        ))

    return load_suggestions                     # may be empty, one item, or several

#======================================
# RULE 8 - New Excercises
#-----------------------------------------------------------------------------
# Spec:   12 or more sessions on the current exercise set (sessions since the
#         current resistance doses were created).
# Action: One suggestion that swaps in a new exercise for each category, taken
#         from exercise_catalog.csv and different from the current one.
# =============================================================================
def load_exercise_catalog(catalog_file_path):
# `with` opens the file and closes it automatically, even if an error happens.
    with open(catalog_file_path, newline="", encoding="utf-8") as catalog_file:
        csv_reader = csv.DictReader(catalog_file)   # uses the first row as dict keys
        return [
            {header.strip().lower(): (cell_value or "").strip()
             for header, cell_value in csv_row.items()}
            for csv_row in csv_reader
        ]


def r8_new_exercises(patient_sessions, resistance_doses, exercise_catalog):
    if not resistance_doses:                    # no resistance program -> nothing to rotate
        return None

    # The current exercise set started on the date the newest NEW EXERCISE was prescribed.
    # A load change makes a new dose version of the SAME exercise (dose_version 2, 3, ...), so it
    # must not restart the 12-session count; only a first version (dose_version 1) starts an exercise.
    first_version_dates = [dose.created_date for dose in resistance_doses
                           if getattr(dose, "dose_version", 1) == 1]
    current_set_start_date = max(first_version_dates
                                 or [dose.created_date for dose in resistance_doses])

    # Count sessions on or after that date. sum(1 for ...) counts matching items.
    sessions_on_current_set = sum(
        1 for session in patient_sessions if session.session_date >= current_set_start_date
    )
    if sessions_on_current_set < SESSIONS_BEFORE_NEW_EXERCISES:
        return None

    # For each current exercise, find a replacement from the same category.
    exercise_swaps = []
    for resistance_dose in resistance_doses:
        replacement_options = [
            catalog_row["exercise"] for catalog_row in exercise_catalog
            if names_match(catalog_row.get("category"), resistance_dose.category)
            and not names_match(catalog_row.get("exercise"), resistance_dose.exercise)
        ]
        if not replacement_options:             # catalog has no alternative for this category
            continue

        # Take the first option in file order, so the result is the same every run.
        replacement_exercise = replacement_options[0]

        current_load_kg = to_float(resistance_dose.load_kg)
        if current_load_kg:                     # loaded exercise -> 60%, rounded to 0.5 kg
            starting_load_kg = round_to_nearest_half_kg(current_load_kg * NEW_EXERCISE_LOAD_FRACTION)
        else:                                   # bodyweight / no load recorded
            starting_load_kg = None

        exercise_swaps.append({
            "dose_id": resistance_dose.dose_id,
            "category": resistance_dose.category,
            "from_exercise": resistance_dose.exercise,
            "to_exercise": replacement_exercise,
            "from_load_kg": current_load_kg,
            "to_load_kg": starting_load_kg,
        })

    if not exercise_swaps:
        return None

    # One readable line per swap, e.g. "Push: Chest Press -> Incline Press at 7.5 kg"
    swap_descriptions = []
    for swap in exercise_swaps:
        description = f"{swap['category']}: {swap['from_exercise']} -> {swap['to_exercise']}"
        if swap["to_load_kg"] is not None:
            description += f" at {swap['to_load_kg']:g} kg"
        swap_descriptions.append(description)

    return build_suggestion(
        rule_name="new_exercises",
        reason=(f"{sessions_on_current_set} sessions on the current exercise set "
                f"(since {current_set_start_date})."),
        suggestion_text="Rotate exercises. " + "; ".join(swap_descriptions),
        target_dose_id=None,                    # changes several doses, so no single target
        proposed_change={"swaps": exercise_swaps},
    )


#Running every rule for one patient
def evaluate_patient(participant, patient_sessions, past_appointments,
                     aerobic_dose, resistance_doses, exercise_catalog):
    all_suggestions = []

    # Rules that return one suggestion or None.
    single_rule_results = [
        r1_aerobic_too_easy(patient_sessions, aerobic_dose, participant),
        r2_aerobic_too_hard(patient_sessions, aerobic_dose, participant),
        r3_aerobic_progress(patient_sessions, aerobic_dose),
        r4_safety_pain(patient_sessions),
        r5_participant_request(patient_sessions),
        r6_missed_sessions(past_appointments),
        r8_new_exercises(patient_sessions, resistance_doses, exercise_catalog),
    ]
    for rule_result in single_rule_results:
        if rule_result is not None:             # None means the rule didn't fire
            all_suggestions.append(rule_result)

    # Rule 7 returns a LIST (one per qualifying exercise), so extend instead of append.
    all_suggestions.extend(r7_load_progression(patient_sessions, resistance_doses))

    return all_suggestions