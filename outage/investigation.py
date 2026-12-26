"""Everything known about one investigation, and the report a human gets at the end."""

from dataclasses import dataclass
from pathlib import Path

from outage.incident import Incident
from outage.schemas import Fact, Theory
from pipeline import settings
from pipeline.case import CaseFile
from pipeline.schemas import FixReport
from pipeline.watcher import Watcher
from pipeline.workspace import Workspace


@dataclass
class Experiment:
    """One time the outage was played again."""

    kind: str  # unchanged, without, repair or more_history
    title: str
    result: dict

    @property
    def rang(self) -> bool:
        return self.result["alarmAt"] is not None

    @property
    def summary(self) -> str:
        alarm = f"the alarm rang after {(self.result['alarmAt'] - self.result['releasedAt']) / 1000:.0f} s" if self.rang else "no alarm"
        return f"{alarm}, {self.result['slow']} of {self.result['visits']} visits too slow, longest wait {self.result['longestMs']} ms"


class Investigation(CaseFile):
    def __init__(self, incident: Incident, workspace: Workspace, output: Path = settings.OUTPUT) -> None:
        super().__init__(f"outage-{incident.name}", output)
        self.incident = incident
        self.workspace = workspace
        self.watcher = Watcher()
        self.facts: dict[str, list[Fact]] = {}
        self.theories: list[Theory] = []
        self.experiments: list[Experiment] = []
        self.cleared: dict[str, str] = {}  # suspects without whom the alarm still rang
        self.fix: FixReport | None = None
        self.fix_rounds = 0
        self.edits: list[list[str]] = []
        self.history: int | None = None
        self.outcome = "unfinished"

    @property
    def theory(self) -> Theory | None:
        return self.theories[-1] if self.theories else None

    @property
    def open_suspects(self) -> list[str]:
        return [name for name in self.incident.suspects if name not in self.cleared]

    def suspect_text(self) -> str:
        change = self.incident.changes.get(self.theory.suspect)
        return f"{change['id']}, \"{change['title']}\"" if change else f"the program {self.theory.suspect}"

    # --- files for humans ---

    def write_report(self, decision: str) -> None:
        patch = self.workspace.diff()
        repair = "No code was changed. The release is innocent."
        if patch:
            self._write("fix.patch", patch)
            repair = f"{self.fix.what_changed}\n\n```diff\n{patch.rstrip()}\n```"
        self._write(
            "incident_report.md",
            f"""# Incident report: {self.incident.name}

**{decision}**

{self.incident.data["alarm"]["text"]}. {self.incident.times}

## Cause
{self.suspect_text()}

{self.theory.cause}

{self._facts(self.theory.because)}

## Who is innocent
{self._bullets([f"{item.suspect}: {item.why}" for item in self.theory.ruled_out])}

## Proof
The same outage was played again each time.

{self._experiments()}

## Repair
{repair}

## So it does not happen again
{self.theory.advice}
""",
        )

    def write_needs_human(self, why: str) -> None:
        ideas = [f"{theory.suspect}: {theory.cause}" for theory in self.theories]
        everything = [fact for facts in self.facts.values() for fact in facts]
        self._write(
            "needs_human.md",
            f"""# A human needs to look at this outage: {self.incident.name}

## Why the team stopped
{why}

{self.incident.data["alarm"]["text"]}. {self.incident.times}

## What we know
{self._facts(everything)}

## Ideas so far
{self._bullets(ideas)}

## Experiments
{self._experiments()}
""",
        )

    def _facts(self, facts: list[Fact]) -> str:
        return self._bullets([f"{fact.text} ({', '.join(fact.sources)})" for fact in facts])

    def _experiments(self) -> str:
        return self._bullets([f"{item.title}: {item.summary}" for item in self.experiments])
