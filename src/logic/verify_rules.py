"""
what it checks: 
  1. exactly ONE pending suggestion each for P001-P008, from the expected rule
  2. NOTHING for P009-P018 (any other participant should have zero)
  3. running run_rules_v2 TWICE creates no duplicates (counts don't change)

"""

import sys                                     

from models import app, db, Suggestion, patient_schema, list_patients
from .run_rules import as_of_date                  # your original runner's "pretend today"
from .run_rules import run_rules_for_all_patients as run_all   # the 4.3 runner

# the expected and rules that should fire 
EXPECTED_RULE_BY_PARTICIPANT = {
    "P001": "aerobic_too_easy",
    "P002": "aerobic_too_hard",
    "P003": "aerobic_progress",
    "P004": "safety_pain",
    "P005": "missed_sessions",
    "P006": "participant_request",
    "P007": "load_progression",
    "P008": "new_exercises",
}

#all individuals not in this table should receive nothing

ALL_RULE_NAMES = ["aerobic_too_easy", "aerobic_too_hard", "aerobic_progress", "safety_pain",
                  "participant_request", "missed_sessions", "load_progression", "new_exercises"]


def delete_rule_suggestions():
    """--reset: remove pending suggestions created by our rules, in every schema.
    SQL: DELETE FROM suggestions WHERE status = 'pending' AND rule_name IN (...);
    Approved/rejected suggestions are kept (they're the CEP's decisions)."""
    for patient in list_patients():
        db.session.expunge_all()
        with patient_schema(patient.participant_id):
            (Suggestion.query
             .filter(Suggestion.status == "pending", Suggestion.rule_name.in_(ALL_RULE_NAMES))
             .delete(synchronize_session=False))
            db.session.flush()                  # patient_schema() commits at the end


def read_pending_suggestions():
    """Returns {participant_id: [(rule_name, suggestion_text), ...]} from the database.
    SQL (per schema): SELECT rule_name, suggestion FROM suggestions WHERE status = 'pending';
    We copy the values into plain tuples INSIDE the block, so they stay valid after
    the schema switches back."""
    pending_by_participant = {}
    for participant_id in [patient.participant_id for patient in list_patients()]:
        db.session.expunge_all()
        with patient_schema(participant_id):
            rows = (db.session.query(Suggestion.rule_name, Suggestion.suggestion)
                    .filter_by(status="pending").all())
            pending_by_participant[participant_id] = [(row[0], row[1]) for row in rows]
    return pending_by_participant


def compare_with_expected(pending_by_participant):
    """Print one line per participant and return the number of problems found."""
    problem_count = 0
    for participant_id, suggestions in pending_by_participant.items():
        rule_names = [rule_name for rule_name, _ in suggestions]
        expected_rule = EXPECTED_RULE_BY_PARTICIPANT.get(participant_id)   # None for P009+

        if expected_rule is None:
            is_correct = (rule_names == [])                 # should have nothing
            expected_text = "nothing"
        else:
            is_correct = (rule_names == [expected_rule])    # exactly one, the right one
            expected_text = expected_rule

        status = "OK  " if is_correct else "FAIL"
        if not is_correct:
            problem_count += 1
        got_text = ", ".join(rule_names) if rule_names else "nothing"
        print(f"  {status} {participant_id}: expected {expected_text:<20} got {got_text}")
        for _, suggestion_text in suggestions:              # show what the CEP would see
            print(f"         -> {suggestion_text}")
    return problem_count



def count_all(pending_by_participant):
    """Total number of pending suggestions across every participant."""
    return sum(len(suggestions) for suggestions in pending_by_participant.values())


if __name__ == "__main__":
    with app.app_context():
        print(f"as_of_date = {as_of_date()}\n")

        if "--reset" in sys.argv:
            print("Deleting old pending rule suggestions...\n")
            delete_rule_suggestions()

        # RUN 1: Should curate expected suggestions
        run_all()
        after_first_run = read_pending_suggestions()
        print("After run 1:")
        problems = compare_with_expected(after_first_run)


        #RUN 2: Should make nothing new

        run_all()
        after_second_run = read_pending_suggestions()
        first_total, second_total = count_all(after_first_run), count_all(after_second_run)
        no_duplicates = (first_total == second_total)
        print(f"\nRun twice: {first_total} pending after run 1, {second_total} after run 2 -> "
              f"{'OK, no duplicates' if no_duplicates else 'FAIL, duplicates created'}")

        if problems == 0 and no_duplicates:
            print("\nALL CHECKS PASSED. Now compare with data/answer_key/check_rules.py.")
        else:
            print(f"\n{problems} participant(s) wrong"
                  + ("" if no_duplicates else " and duplicates were created")
                  + ". If old suggestions are in the way, try: python verify_rules.py --reset")


            