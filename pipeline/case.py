"""Everything known about one piece of customer feedback, plus the files we write about it.

The Jira ticket and the merge request are local files for now. Connecting the real
services later only means replacing `write_jira` and `write_merge_request`.
"""

import difflib
import re
from datetime import datetime
from itertools import count
from pathlib import Path

from pipeline import settings
from pipeline.schemas import AcceptanceReport, FixReport, Reproduction, Symptom
from pipeline.watcher import Watcher
from pipeline.workspace import Workspace


def _new_folder(output: Path, name: str) -> Path:
    """Two runs that start in the same second get a folder each."""
    for number in count(1):
        folder = output / (name if number == 1 else f"{name}_{number}")
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            continue


class CaseFile:
    """A folder with a log. The log is kept as text for humans, and as data for replays."""

    def __init__(self, name: str, output: Path) -> None:
        self.name = name
        self.folder = _new_folder(output, f"{datetime.now():%Y-%m-%d_%H%M%S}_{name}")
        self.started = datetime.now()
        self.events: list[dict] = []

    def log(self, who: str, what: str, code: str = "", tone: str = "") -> None:
        now = datetime.now()
        event = {"at": round((now - self.started).total_seconds(), 1), "who": who, "what": what}
        self.events.append(event | ({"code": code.strip()} if code else {}) | ({"tone": tone} if tone else {}))
        line = f"{now:%H:%M:%S}  {who:<14} {what}"
        print(line, flush=True)
        with (self.folder / "log.txt").open("a", encoding="utf-8") as file:
            file.write(line + "\n")

    def _write(self, name: str, text: str) -> None:
        (self.folder / name).write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")

    @staticmethod
    def _bullets(lines: list[str]) -> str:
        return "\n".join(f"- {line}" for line in lines) or "- None"


class Case(CaseFile):
    def __init__(
        self,
        name: str,
        feedback: str,
        watcher: Watcher,
        output: Path = settings.OUTPUT,
        workspace: Workspace | None = None,
    ) -> None:
        super().__init__(name, output)
        self.feedback = feedback
        self.watcher = watcher
        self.workspace = workspace or Workspace()
        self.jira_id = f"{self.workspace.app.ticket_prefix}-{len(list(output.glob('*/jira.md'))) + 1}"

        self.rules = self.workspace.read(self.workspace.app.rules)
        self.rule_ids = set(re.findall(r"\bR\d+\b", self.rules))

        self.symptom: Symptom | None = None
        self.reproduction: Reproduction | None = None
        self.reproduction_tries = 0
        self.no_bug_questioned = False
        self.criteria: dict[str, str] = {}
        self.fix: FixReport | None = None
        self.fix_rounds = 0
        self.proven_attacks: list[str] = []
        self.reviewer_notes: list[str] = []
        self.acceptance: AcceptanceReport | None = None
        self.outcome = "unfinished"

    def save_tried_test(self, who: str, result: str, code: str) -> None:
        """Keep every test an agent tried, so a human can judge how hard it really looked."""
        with (self.folder / "tests_tried.md").open("a", encoding="utf-8") as file:
            file.write(f"## {who}: {result}\n```\n{code.strip()}\n```\n\n")

    # --- files for humans ---

    def write_jira(self) -> None:
        r = self.reproduction
        self._write(
            "jira.md",
            f"""# {self.jira_id}: {self.symptom.title}

**Type:** Bug

## Problem
{r.problem_statement}

## Input case
{r.input_case}

## What happens now
{r.actual_result}

## Correct behaviour
{r.correct_result}

Business rules: {", ".join(r.rule_ids)}

## Acceptance criteria
{self.criteria_text()}

## Test that shows the bug
```
{r.test_code.strip()}
```
""",
        )

    def write_merge_request(self) -> None:
        checks = {check.criterion_id: check for check in self.acceptance.checks}
        criteria = "\n".join(f"- [x] {key}: {text}\n  - {checks[key].evidence}" for key, text in self.criteria.items())
        self._write("fix.patch", self.patch())
        self._write(
            "merge_request.md",
            f"""# Merge request for {self.jira_id}: {self.symptom.title}

**Status: WAITING FOR HUMAN REVIEW.** Nothing has been merged.

## Root cause
{self.fix.root_cause}

## Fix
{self.fix.what_changed}

Files changed: {", ".join(self.workspace.changed_files())}

## Proof, checked by code
- The new test fails on the original code, so the bug was real
- The new test passes with the fix
- All existing tests still pass, and none of them were changed

## Acceptance criteria
{criteria}

## Review
Fix rounds: {self.fix_rounds}. Proven attacks that are now fixed: {len(self.proven_attacks)}.

Reviewer notes, none of them blocking:
{self._bullets(self.reviewer_notes)}

{self._watcher_text()}

## What changed for customers
The same simple situations on the old and the new code, each starting fresh.

{self.workspace.behaviour_changes()}

## Changes
```diff
{self.patch().rstrip()}
```
""",
        )

    def write_needs_human(self, why: str) -> None:
        diff = self.workspace.diff()
        self._write(
            "needs_human.md",
            f"""# A human needs to look at this: {self.name}

## Why it stopped
{why}

## What we know
- Problem: {self.reproduction.problem_statement if self.reproduction else "not established"}
- Suspected cause: {self.fix.root_cause if self.fix else "not found"}
- Fix rounds used: {self.fix_rounds} of {settings.MAX_FIX_ROUNDS}

{self._watcher_text()}

## Unfinished changes
{f"```diff{chr(10)}{diff.rstrip()}{chr(10)}```" if diff else "None."}

## What you can do
- Fix it yourself, starting from the notes above
- Run it again with a clearer description
- If one watcher rule is getting in the way, run it again with `--bypass RULE --reason "why"`

## Original feedback
{self.feedback.strip()}
""",
        )

    def write_not_a_bug(self, why: str) -> None:
        self._write("not_a_bug.md", f"# Not a bug: {self.name}\n\n{why}\n\n## Original feedback\n{self.feedback.strip()}")

    # --- pieces of text ---

    def criteria_text(self) -> str:
        return "\n".join(f"- {key}: {text}" for key, text in self.criteria.items())

    def patch(self) -> str:
        """The fix plus the new test, in the format `git apply` understands."""
        test = self.workspace.read(self.workspace.app.repro_test).splitlines(keepends=True)
        new_test = difflib.unified_diff([], test, fromfile="/dev/null", tofile=f"b/{self.workspace.app.repro_test}")
        return self.workspace.diff() + "".join(new_test)

    def _watcher_text(self) -> str:
        bypass = f"\n\n**Bypassed by a human:** {self.watcher.bypass}. Reason: {self.watcher.reason}" if self.watcher.bypass else ""
        return f"## Watcher\nFinal score: {self.watcher.score}\n\n{self._bullets(self.watcher.history)}{bypass}"
