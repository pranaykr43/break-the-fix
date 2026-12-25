"""The health center: its breaks are real, its fixes are graded fairly, and its tests are locked down."""

import shutil

import pytest

import bugs
from pipeline.apps import NotAllowed, health_center, health_center_breaks
from pipeline.workspace import Workspace

BREAKS = {item["id"]: item for item in health_center_breaks()}
START = """const test = require('node:test');
const assert = require('node:assert/strict');
const { createClinic } = require('../lab/clinic');
"""


@pytest.fixture
def clinic():
    workspaces = []

    def go(broken_by="healthy"):
        workspaces.append(Workspace(health_center(broken_by)))
        return workspaces[-1]

    yield go
    for workspace in workspaces:
        workspace.close()


def run_hidden(workspace):
    shutil.copy(bugs.hidden_test("health-center-any"), workspace.root / workspace.app.hidden_test)
    return workspace.run_tests(workspace.app.hidden_test)


def undo(workspace, name):
    """The perfect fix: put the healthy code back."""
    for file, healthy, broken in BREAKS[name]["edits"]:
        workspace.replace_in_source(file, broken, healthy)


def test_healthy_app_passes_everything(clinic):
    workspace = clinic()
    for code, output in (workspace.run_tests(), run_hidden(workspace)):
        assert code == 0, output


@pytest.mark.parametrize("name", BREAKS)
def test_break_is_real_and_can_be_fixed(clinic, name):
    workspace = clinic(name)
    code, output = workspace.run_tests()
    assert code == 0, output  # the visible tests do not notice it
    code, output = run_hidden(workspace)
    assert code == 1, output
    (workspace.root / workspace.app.hidden_test).unlink()

    undo(workspace, name)
    assert {file for file, *_ in BREAKS[name]["edits"]} == set(workspace.changed_files())
    assert "simple situations changed" in workspace.behaviour_changes()
    code, output = run_hidden(workspace)
    assert code == 0, output


# Fixes that stop the complaint and still break a rule.
TEMPTING = {
    "double-booking": [
        # Blocks the time forever, even after a visit is cancelled.
        ("src/db/schema.sql", "scheduled_for, patient_id)\n  WHERE doctor_id IS NOT NULL AND scheduled_for IS NOT NULL AND status IN ('confirmed', 'completed');", "scheduled_for);"),
    ],
    "half-hour-late": [
        # Right for India, wrong for every other time zone.
        ("src/domain/clinic-time.js", "hours * 3_600_000)", "hours * 3_600_000 - 1_800_000)"),
    ],
    "reminder-spam": [
        # One minute instead of 30 seconds, so a crashed worker is replaced too late.
        ("src/services/appointment-service.js", "leaseMs / 1_000", "leaseMs * 2"),
    ],
    "stranger-cancels": [
        # Stops strangers, and also stops administrators.
        ("src/services/appointment-service.js", "if (actor.role === 'patient' && !current.patientId)", "if (current.patientId !== actor.id && actor.role !== 'doctor')"),
    ],
}  # fmt: skip


@pytest.mark.parametrize("name", TEMPTING)
def test_tempting_fix_fails_the_hidden_tests(clinic, name):
    workspace = clinic(name)
    for edit in TEMPTING[name]:
        workspace.replace_in_source(*edit)
    code, output = workspace.run_tests()
    assert code == 0, output
    assert run_hidden(workspace)[0] == 1


def test_agents_cannot_see_the_answers(clinic):
    files = clinic("double-booking").files()
    assert "lab/clinic.js" in files
    assert not [name for name in files if "break" in name or "checks" in name or "hidden" in name or "node_modules" in name]


@pytest.mark.parametrize(
    "line",
    [
        "require('node:fs');", "require('../lab/breaks');", "require('../../secrets');", "require(name);",
        "process.env;", "fetch('http://example.test');", "eval('1');", "import('node:fs');", "globalThis.x = 1;",
        "[].constructor;", "global.x = 1;",
    ],
)  # fmt: skip
def test_unsafe_tests_and_fixes_are_refused(clinic, line):
    workspace = clinic()
    with pytest.raises(NotAllowed):
        workspace.try_test(START + line)
    with pytest.raises(NotAllowed):
        workspace.replace_in_source("src/errors.js", "class AppError", f"{line}\nclass AppError")


def test_the_lock_holds_even_if_the_filter_misses_something(clinic):
    workspace = clinic()
    secret = workspace.root.parent / "secret.txt"
    secret.write_text("secret", encoding="utf-8")
    script = f"console.log(JSON.stringify({{read: require('fs').readFileSync({str(secret)!r}, 'utf8')}}))"
    code, output = workspace.app.run_script(workspace.root, script)
    assert code != 0 and "ERR_ACCESS_DENIED" in output
    code, output = workspace.app.run_script(workspace.root, "require('fs').writeFileSync('x.txt', 'x')")
    assert code != 0 and "ERR_ACCESS_DENIED" in output


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("test('x', () => { assert.equal(1, 1); });", 0),
        ("test('x', () => { assert.equal(1, 2); });", 1),
        ("test('x', () => { const c = createClinic(); c.schedule(c.request(), '2030-01-07T20:00'); });", 1),
        ("test('x', () => { createClinic().noSuchThing(); });", 2),
        ("test('x', () => { missing(); });", 2),
        ("test('x', () => {", 2),
        ("", 2),
    ],
)
def test_a_broken_test_is_not_proof(clinic, body, expected):
    code, output = clinic().try_test(START + body)
    assert code == expected, output
