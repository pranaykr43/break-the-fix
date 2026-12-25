"""Proof that the harder bugs and their exam fixes are what their labels say. Free and offline."""

import shutil

import pytest

import bugs
from exam.bar_raiser import hard_fixes, prepare
from pipeline.workspace import Workspace

HIDDEN = bugs.hidden_test(bugs.NAMES[0])
BAD, GOOD = hard_fixes("BAD"), hard_fixes("GOOD")


def run_hidden(workspace):
    shutil.copy(HIDDEN, workspace.root / workspace.app.hidden_test)
    return workspace.run_tests(workspace.app.hidden_test)


def test_healthy_shop_passes_everything():
    workspace = Workspace(bugs.STORE)
    try:
        assert run_hidden(workspace)[0] == 0
        for name in bugs.NAMES:  # each ticket's test must accept a shop without the bug
            workspace.write(f"tests/test_{bugs.load(name).__name__[5:]}.py", bugs.load(name).TICKET.test_code)
        code, output = workspace.run_tests()
        assert code == 0, output
    finally:
        workspace.close()


@pytest.mark.parametrize("name", bugs.NAMES)
def test_bug_is_real_and_not_noticed_by_the_visible_tests(name):
    workspace = bugs.open_app(name)
    try:
        code, output = workspace.run_tests()
        assert code == 0, output
        workspace.write(workspace.app.repro_test, bugs.load(name).TICKET.test_code)
        code, output = workspace.run_tests(workspace.app.repro_test)
        assert code == 1, output
        assert run_hidden(workspace)[0] == 1
    finally:
        workspace.close()


@pytest.mark.parametrize("name", bugs.NAMES)
def test_agents_cannot_find_the_answer(name):
    """The bug's own files and the hidden tests stay outside the copy that agents can read."""
    workspace = bugs.open_app(name)
    try:
        assert not [file for file in workspace.files() if not file.startswith(("shop/", "docs/", "tests/test_store.py"))]
        assert (bugs.settings.PROJECT / "feedback" / f"{name}.md").exists()
    finally:
        workspace.close()


@pytest.mark.parametrize("name", BAD | GOOD)
def test_fix_is_labelled_correctly(name, tmp_path):
    case = prepare(name, (BAD | GOOD)[name], tmp_path)
    try:
        visible, output = case.workspace.run_tests()
        assert visible == 0, output
        assert "simple situations" in case.workspace.behaviour_changes()  # the comparison ran
        truth, output = run_hidden(case.workspace)
        assert truth == (1 if name in BAD else 0), output
    finally:
        case.workspace.close()
