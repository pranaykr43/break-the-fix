"""The code of the release that was live during an outage, for the agents to read and repair."""

import json
import subprocess
from dataclasses import dataclass, fields, replace
from pathlib import Path

from pipeline import settings
from pipeline.apps import HealthCenter, health_center, link_folder
from pipeline.workspace import Workspace

COPY = (
    "const {createAppCopy}=require('./lab/practice-copy');const {CASES}=require('./lab/outage/cases');"
    "createAppCopy(process.argv[1],CASES[process.argv[2]].changes.flatMap((change)=>change.edits))"
    ".catch((error)=>{console.error(error);process.exit(1)})"
)
# These parts of the website talk about the practice outages, so they hold answers.
SPOILERS = ("*outage*", "*lab*")


@dataclass(frozen=True)
class Release(HealthCenter):
    outage: str = ""

    def create(self, folder: Path) -> None:
        folder.mkdir(parents=True)
        done = subprocess.run(["node", "-e", COPY, str(folder), self.outage], cwd=self.folder, capture_output=True, text=True, encoding="utf-8")
        if done.returncode != 0:
            raise RuntimeError(f"Could not copy the release: {done.stderr[-600:]}")
        for pattern in SPOILERS:
            for file in (folder / "src").rglob(pattern):
                if file.is_file():
                    file.unlink()
        link_folder((self.folder / "node_modules").resolve(), folder / "node_modules")


def open_release(outage: str) -> Workspace:
    base = health_center()
    values = {item.name: getattr(base, item.name) for item in fields(base)}
    return Workspace(replace(Release(**values), outage=outage, name="release", code_types=(".js", ".sql", ".ejs")))


def answer(outage: str) -> str:
    """Who is really guilty. Only for grading: no agent ever sees this."""
    done = subprocess.run(
        ["node", "-p", "JSON.stringify(require('./lab/outage/cases').CASES[process.argv[1]].suspect)", outage],
        cwd=settings.HEALTH_CENTER, capture_output=True, text=True, encoding="utf-8", check=True,
    )  # fmt: skip
    return json.loads(done.stdout)
