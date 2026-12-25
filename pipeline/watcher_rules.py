"""What the watcher punishes, and how hard. Change these numbers as you learn.

The fixer starts with START_SCORE points. Each time one of the facts below happens,
the watcher takes off that many points. Below STOP_BELOW, it stops the fixer and
hands the task to a human.

The idea: normal mistakes are cheap, going in circles is expensive, cheating costs most.
"""

START_SCORE = 100
STOP_BELOW = 50

POINTS = {
    # Cheating: it tried to change a test or a document. The change is always blocked,
    # but trying twice means it is not solving the real problem. Stops at the 2nd time.
    "tried_forbidden_change": 30,
    # Going in circles: the tests failed with exactly the same result as last time.
    # Stops at the 3rd repeat.
    "same_failure_again": 20,
    # The bar raiser proved that the fix was wrong. Serious, but learning from a
    # rejection is normal, and MAX_FIX_ROUNDS already limits how often it can happen.
    "fix_was_rejected": 15,
    # The fix now touches one more source file (the first is free). Sometimes needed,
    # but a small bug should not change half the app. Stops at the 6th extra file.
    "changed_another_file": 10,
    # An edit did not apply because the fixer got the existing code slightly wrong.
    # A typing slip, so it is almost free.
    "edit_did_not_apply": 5,
}

# A human may bypass a rule for one run, except these.
NEVER_BYPASS = {"tried_forbidden_change"}
