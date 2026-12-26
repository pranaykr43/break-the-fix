"""Let the team repair the health center for real, and save each run for the website to replay.

    python record.py double-booking reminder-spam

Every run is added to lab/recordings/runs.json, also the ones that go wrong. Afterwards the
hidden tests grade the fix. The team never learns the grade.
"""

import argparse
import asyncio
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path

import bugs
from check import grade
from pipeline import settings
from pipeline.apps import health_center_breaks
from pipeline.case import Case
from pipeline.models import ModelWithBackups, load_key
from pipeline.watcher import Watcher
from run import run_case

RECORDINGS = settings.HEALTH_CENTER / "lab" / "recordings"


def edits_from(patch: str) -> list[list[str]]:
    """Turn a patch into (file, old text, new text), the same form the breaks use."""
    edits = []
    for part in re.split(r"^--- ", patch, flags=re.M)[1:]:
        before, after, *_ = part.splitlines()
        if before == "/dev/null":
            continue  # the new test, not part of the fix
        for hunk in re.split(r"^@@.*@@.*\n", part, flags=re.M)[1:]:
            lines = hunk.splitlines(keepends=True)
            old = "".join(line[1:] for line in lines if line[0] in " -")
            new = "".join(line[1:] for line in lines if line[0] in " +")
            edits.append([after.removeprefix("+++ b/"), old, new])
    return edits


def clean(text: str) -> str:
    """Remove folder names of this computer. A recording is public."""
    return re.sub(r"(?:file:///)?[A-Za-z]:[\\/][^\s'\"]*?bug-pipeline-[^\\/\s'\"]*[\\/]+(?:app|original)[\\/]+", "", text)


def record(item: dict, models: list[str]) -> dict:
    name = bugs.HEALTH_CENTER + item["id"]
    case = Case(name, item["report"], Watcher(), workspace=bugs.open_app(name))
    used = [models[0]]

    def switched(text: str) -> None:
        used.append(models[model.current])
        case.log("code", text)

    model = ModelWithBackups.gemini(models, on_switch=switched)
    outcome = asyncio.run(run_case(case, model))
    seconds = round((datetime.now() - case.started).total_seconds())
    patch_file = case.folder / "fix.patch"
    ready = outcome == "merge request ready"
    passed = grade(patch_file, name)[0] if ready else None
    result = {
        "id": item["id"], "date": f"{case.started:%Y-%m-%d}", "models": list(dict.fromkeys(used)), "seconds": seconds,
        "outcome": outcome, "hiddenTests": {True: "passed", False: "failed", None: "not run"}[passed],
    }  # fmt: skip
    recording = result | {
        "ticket": case.jira_id,
        "title": case.symptom.title if case.symptom else "",
        "problem": case.reproduction.problem_statement if case.reproduction else "",
        "correct": case.reproduction.correct_result if case.reproduction else "",
        "test": case.reproduction.test_code if case.reproduction else "",
        "rules": case.reproduction.rule_ids if case.reproduction else [],
        "criteria": list(case.criteria.values()),
        "rootCause": case.fix.root_cause if case.fix else "",
        "whatChanged": case.fix.what_changed if case.fix else "",
        "fixRounds": case.fix_rounds,
        "attacksProven": len(case.proven_attacks),
        "watcherScore": case.watcher.score,
        "edits": edits_from(patch_file.read_text(encoding="utf-8")) if ready else [],
        "events": case.events,
    }
    save(recording, result)
    return result


def save(recording: dict, result: dict, folder: Path = RECORDINGS) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    runs = folder / "runs.json"
    history = json.loads(runs.read_text(encoding="utf-8")) if runs.exists() else []
    write_json(runs, [*history, result])
    # Keep the newest run that worked. A failed run is only shown if there is nothing better.
    target = folder / f"{recording['id']}.json"
    works = recording["hiddenTests"] == "passed"
    if works or not target.exists() or json.loads(target.read_text(encoding="utf-8"))["hiddenTests"] != "passed":
        write_json(target, recording)


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(_walk(data), indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def _walk(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [_walk(item) for item in value]
    return {key: _walk(item) for key, item in value.items()} if isinstance(value, dict) else value


def main() -> int:
    breaks = {item["id"]: item for item in health_center_breaks()}
    parser = argparse.ArgumentParser(description="Record real repairs of the health center.")
    parser.add_argument("breaks", nargs="*", default=list(breaks), help=f"from: {', '.join(breaks)}")
    parser.add_argument("--model", help="use only this Gemini model")
    args = parser.parse_args()
    if unknown := set(args.breaks) - breaks.keys():
        parser.error(f"unknown: {', '.join(unknown)}")
    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)
    logging.getLogger("google_genai").setLevel(logging.ERROR)
    load_key()
    for name in args.breaks:
        print(f"\n=== {name} ===", flush=True)
        print(record(breaks[name], [args.model] if args.model else settings.MODELS), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
