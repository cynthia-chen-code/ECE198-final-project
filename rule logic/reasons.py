"""

what this file does
- decides which rules occur and rewrites suggestions as reasons
- the reason is what CEP reads before approaving dosages, so numbers are needed
    - sessions, dates looked at, actual numbers, threshold and proposed change are included
- Example (R-1):
        "In the last 3 sessions (Nov 1, Nov 3 and Nov 5) P001 spent 25, 17 and
         17 of 20 prescribed minutes below the target zone (111–131 bpm), with
         effort 4. Threshold: at least 40% below the zone in every session.
         The workload may be too easy. Suggest raising the zone to 116–136 bpm."

"""


import rulemaking

#PART 2 - FORMATTING HELP HELPER FUNCTIONS 

def patient_label(participant):
    ##The participant's ID, e.g. "P001". getattr(..., default) avoids a crash
    ##if the object has no participant_id (like some fake test data)."""
    return getattr(participant, "participant_id", None) or "The participant"


def format_number(value):
    #20.0 -> "20", 12.5 -> "12.5", None -> "?" (so missing data is visible)."""
    number = rulemaking.to_float(value)
    return "?" if number is None else f"{number:g}"


def join_in_english(items):
    #["a"] -> "a"   ["a", "b"] -> "a and b"   ["a", "b", "c"] -> "a, b and c" """
    items = [str(item) for item in items]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def say_once_if_all_same(values):
    formatted_values = [format_number(value) for value in values]
    if len(set(formatted_values)) == 1:                 # a set keeps unique values only
        return formatted_values[0]
    return join_in_english(formatted_values)


def format_day(day):
    #date(2026, 11, 3) -> "Nov 3"   (%b = short month name)"""
    return f"{day:%b} {day.day}"


def format_session_dates(sessions_oldest_first):
#list of sessions
    return join_in_english(format_day(session.session_date) for session in sessions_oldest_first)


def format_zone(low_bpm, high_bpm):
    #100, 120 -> "100–120 bpm" (en dash, like the spec's example)"""
    return f"{low_bpm}–{high_bpm} bpm"


def oldest_first(newest_first_list, how_many):
    #Take the newest `how_many` items and flip them into time order (oldest -> newest),
    #which reads more naturally in a sentence."""
    return list(reversed(newest_first_list[:how_many]))


#PART 2 - ONE REASION BUILDER FOR EACH RULE
# Each builder gets:
#   suggestion    the dict rulemaking.py returned (has proposed_change, target_dose_id)
#   patient_data  a dict with the same data the rules saw:
#                 "participant", "sessions", "appointments",
#                 "aerobic_dose", "resistance_doses"
# and returns the new reason text. Thresholds come from rulemaking.py's
# constants, so if a threshold changes there, the reason text follows.
# =============================================================================


def reason_r1_aerobic_too_easy(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.TOO_EASY_SESSIONS_TO_CHECK)
    change = suggestion["proposed_change"]              # the numbers the rule calculated
    return (
         f"In the last {rm.TOO_EASY_SESSIONS_TO_CHECK} sessions ({format_session_dates(sessions)}) "
        f"{patient_label(patient_data['participant'])} spent "
        f"{join_in_english(format_number(s.min_below_zone) for s in sessions)} of "
        f"{say_once_if_all_same(s.prescribed_min for s in sessions)} prescribed minutes below the "
        f"target zone ({format_zone(change['intensity_low_bpm']['from'], change['intensity_high_bpm']['from'])}), "
        f"with effort {say_once_if_all_same(s.effort for s in sessions)}. "
        f"Threshold: at least {rm.TOO_EASY_MIN_BELOW_ZONE_RATIO:.0%} below the zone in every session. "
        f"The workload may be too easy. Suggest raising the zone to "
        f"{format_zone(change['intensity_low_bpm']['to'], change['intensity_high_bpm']['to'])}."
    )

def reason_r2_aerobic_too_hard(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.TOO_HARD_SESSIONS_TO_CHECK)
    change = suggestion["proposed_change"]
    return (
        f"In the last {rm.TOO_HARD_SESSIONS_TO_CHECK} sessions ({format_session_dates(sessions)}) "
        f"{patient_label(patient_data['participant'])} spent "
        f"{join_in_english(format_number(s.min_above_zone) for s in sessions)} of "
        f"{say_once_if_all_same(s.prescribed_min for s in sessions)} prescribed minutes above the "
        f"target zone ({format_zone(change['intensity_low_bpm']['from'], change['intensity_high_bpm']['from'])}), "
        f"with effort {say_once_if_all_same(s.effort for s in sessions)}. "
        f"Threshold: at least {rm.TOO_HARD_MIN_ABOVE_ZONE_RATIO:.0%} above the zone and effort "
        f"{rm.TOO_HARD_MIN_EFFORT} or more in every session. "
        f"The workload may be too hard. Suggest lowering the zone to "
        f"{format_zone(change['intensity_low_bpm']['to'], change['intensity_high_bpm']['to'])}."
    )

def reason_r3_aerobic_progress(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.PROGRESS_SESSIONS_TO_CHECK)
    duration = suggestion["proposed_change"]["duration_min"]
    return (
        f"In the last {rm.PROGRESS_SESSIONS_TO_CHECK} sessions ({format_session_dates(sessions)}) "
        f"{patient_label(patient_data['participant'])} spent "
        f"{join_in_english(format_number(s.min_in_zone) for s in sessions)} of "
        f"{say_once_if_all_same(s.prescribed_min for s in sessions)} prescribed minutes in the "
        f"target zone, with effort {say_once_if_all_same(s.effort for s in sessions)}. "
        f"Threshold: at least {rm.PROGRESS_MIN_IN_ZONE_RATIO:.0%} in the zone and effort "
        f"{rm.PROGRESS_MAX_EFFORT} or less in every session. "
        f"The participant looks ready for longer sessions. Suggest increasing duration from "
        f"{format_number(duration['from'])} to {format_number(duration['to'])} min "
        f"(maximum {rm.DURATION_MAXIMUM_MINUTES})."
    )


def reason_r4_safety_pain(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.PAIN_SESSIONS_TO_CHECK)
    painful_descriptions = [
        f"pain {s.pain}/10 at {s.pain_location or 'an unspecified location'} "
        f"on {format_day(s.session_date)} after completing {format_number(s.minutes_done)} of "
        f"{format_number(s.prescribed_min)} prescribed minutes"
        for s in sessions
        if s.pain is not None and s.pain >= rm.PAIN_FLAG_THRESHOLD
    ]
    return (
        f"{patient_label(patient_data['participant'])} reported {join_in_english(painful_descriptions)}. "
        f"Threshold: pain {rm.PAIN_FLAG_THRESHOLD}/10 or more in either of the last "
        f"{rm.PAIN_SESSIONS_TO_CHECK} sessions ({format_session_dates(sessions)}). "
        f"Safety flag: no dose change; review the pain with the participant before the next session."
    )

def reason_r4_safety_pain(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.PAIN_SESSIONS_TO_CHECK)
    painful_descriptions = [
        f"pain {s.pain}/10 at {s.pain_location or 'an unspecified location'} "
        f"on {format_day(s.session_date)} after completing {format_number(s.minutes_done)} of "
        f"{format_number(s.prescribed_min)} prescribed minutes"
        for s in sessions
        if s.pain is not None and s.pain >= rm.PAIN_FLAG_THRESHOLD
    ]
    return (
        f"{patient_label(patient_data['participant'])} reported {join_in_english(painful_descriptions)}. "
        f"Threshold: pain {rm.PAIN_FLAG_THRESHOLD}/10 or more in either of the last "
        f"{rm.PAIN_SESSIONS_TO_CHECK} sessions ({format_session_dates(sessions)}). "
        f"Safety flag: no dose change; review the pain with the participant before the next session."
    )

def reason_r5_participant_request(suggestion, patient_data):
    rm = rulemaking
    sessions = oldest_first(patient_data["sessions"], rm.REQUEST_SESSIONS_TO_CHECK)
    quoted_requests = [
        f'on {format_day(s.session_date)}: "{(s.participant_request or "").strip()}"'
        for s in sessions
        if (s.participant_request or "").strip()        # skip empty / whitespace-only
    ]
    return (
        f"{patient_label(patient_data['participant'])} made a request {'; '.join(quoted_requests)}. "
        f"Threshold: any request in the last {rm.REQUEST_SESSIONS_TO_CHECK} sessions "
        f"({format_session_dates(sessions)}). "
        f"Flag: no dose change; staff to respond to the request."
    )


def reason_r6_missed_sessions(suggestion, patient_data):
    rm = rulemaking
    appointments = oldest_first(patient_data["appointments"], rm.MISSED_APPOINTMENTS_TO_CHECK)
    missed_dates = join_in_english(format_day(a.appt_datetime.date()) for a in appointments)
    return (
        f"{patient_label(patient_data['participant'])} missed all of their last "
        f"{rm.MISSED_APPOINTMENTS_TO_CHECK} appointments ({missed_dates}); cancelled appointments "
        f"are not counted. Threshold: {rm.MISSED_APPOINTMENTS_TO_CHECK} missed in a row. "
        f"Flag for follow-up: no dose change; contact the participant."
    )

def reason_r7_load_progression(suggestion, patient_data):
    rm = rulemaking
    # RULE 7 can fire once per exercise; target_dose_id tells us which exercise this one is.
    dose = next(d for d in patient_data["resistance_doses"]
                if d.dose_id == suggestion["target_dose_id"])

    # Find that exercise's last 2 sessions again (same search as RULE 7).
    sessions_with_exercise = []                         # (session, its sets) pairs, newest first
    for session in patient_data["sessions"]:
        sets = [r for r in session.resistance_sets if rm.names_match(r.exercise, dose.exercise)]
        if sets:
            sessions_with_exercise.append((session, sets))
        if len(sessions_with_exercise) == rm.LOAD_PROGRESSION_SESSIONS_TO_CHECK:
            break
    sessions_with_exercise.reverse()                    # oldest first for the sentence


    
    load = suggestion["proposed_change"]["load_kg"]
    increase_kg = rulemaking.to_float(load["to"]) - rulemaking.to_float(load["from"])
    return (
        f"In its last {rm.LOAD_PROGRESSION_SESSIONS_TO_CHECK} sessions "
        f"({format_session_dates(session for session, _ in sessions_with_exercise)}) "
        f"{patient_label(patient_data['participant'])} completed "
        f"{join_in_english(len(sets) for _, sets in sessions_with_exercise)} sets of {dose.exercise} "
        f"at {format_number(load['from'])} kg, every set with {rm.TARGET_REPS_PER_SET} reps and good "
        f"form. Threshold: every set {rm.TARGET_REPS_PER_SET} reps with form_ok = 1 at the same load. "
        f"Suggest increasing the load from {format_number(load['from'])} to "
        f"{format_number(load['to'])} kg (+{increase_kg:g} kg)."
    )


def reason_r8_new_exercises(suggestion, patient_data):
    rm = rulemaking
    doses = patient_data["resistance_doses"]
    start_date = max(d.created_date for d in doses)
    session_count = sum(1 for s in patient_data["sessions"] if s.session_date >= start_date)

    swap_descriptions = []
    for swap in suggestion["proposed_change"]["swaps"]:
        text = f"{swap['category']}: {swap['from_exercise']}"
        if swap["from_load_kg"]:
            text += f" {format_number(swap['from_load_kg'])} kg"
        text += f" -> {swap['to_exercise']}"
        if swap["to_load_kg"] is not None:
            text += f" {format_number(swap['to_load_kg'])} kg"
        swap_descriptions.append(text)

    return (
        f"{patient_label(patient_data['participant'])} has done {session_count} sessions on the "
        f"current exercise set since {format_day(start_date)}. "
        f"Threshold: {rm.SESSIONS_BEFORE_NEW_EXERCISES} or more sessions. "
        f"Suggest rotating to new exercises at {rm.NEW_EXERCISE_LOAD_FRACTION:.0%} of the current "
        f"load (rounded to 0.5 kg): {'; '.join(swap_descriptions)}."
    )

#Look-up table: rule_name -> the function that writes its reason.
REASON_BUILDERS = {
    "aerobic_too_easy": reason_r1_aerobic_too_easy,
    "aerobic_too_hard": reason_r2_aerobic_too_hard,
    "aerobic_progress": reason_r3_aerobic_progress,
    "safety_pain": reason_r4_safety_pain,
    "participant_request": reason_r5_participant_request,
    "missed_sessions": reason_r6_missed_sessions,
    "load_progression": reason_r7_load_progression,
    "new_exercises": reason_r8_new_exercises,
}

