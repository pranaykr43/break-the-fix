"""The exam itself must be fair: every fix looks fine, and the answer key knows the truth."""

import pytest

from exam.bar_raiser import prepare
from exam.fixes import BAD, GOOD, NEW_BAD, NEW_GOOD
from pipeline import settings

KEY = (settings.PROJECT / "exam" / "answer_key.py").read_text(encoding="utf-8")


ALL_BAD = BAD | NEW_BAD
ALL = ALL_BAD | GOOD | NEW_GOOD


@pytest.mark.parametrize("name", ALL)
def test_fix_is_labelled_correctly(name, tmp_path):
    case = prepare(name, ALL[name], tmp_path)
    try:
        visible, output = case.workspace.run_tests()
        assert visible == 0, output  # nobody may fail for a reason the reviewer is told about
        truth, output = case.workspace.try_test(KEY)
        assert truth == (1 if name in ALL_BAD else 0), output
    finally:
        case.workspace.close()
