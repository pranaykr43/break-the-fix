"""Let the team find the cause of an outage, and prove it.

    python investigate.py incidents/change-counts.json
    python investigate.py --record change-counts        # makes a fresh outage first

With --publish the run is also saved for the website, whatever its result.
"""

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from google.adk.agents.run_config import RunConfig
from google.adk.models import BaseLlm
from google.adk.runners import InMemoryRunner
from google.genai import types

from outage.agents import READERS
from outage.graph import build_investigation
from outage.incident import Incident
from outage.investigation import Investigation
from outage.release import answer, open_release
from outage.replay import record
from outage.replay import replay as play_again
from pipeline import settings
from pipeline.models import ModelWithBackups, load_key
from record import write_json

INCIDENTS = settings.PROJECT / "incidents"
PUBLISHED = settings.HEALTH_CENTER / "lab" / "recordings" / "outages"


async def investigate(case: Investigation, model: BaseLlm, replay: Callable[..., dict] = play_again) -> str:
    """Run one investigation to the end. Whatever goes wrong, a human gets a clear note."""
    config = RunConfig(
        max_llm_calls=settings.MAX_MODEL_CALLS_PER_RUN, http_options=types.HttpOptions(timeout=settings.MODEL_TIMEOUT_SECONDS * 1000)
    )
    try:
        runner = InMemoryRunner(agent=build_investigation(case, model, replay), app_name="outage_investigation")
        session = await runner.session_service.create_session(app_name="outage_investigation", user_id="local")
        message = types.Content(role="user", parts=[types.Part(text=case.name)])
        async for event in runner.run_async(user_id="local", session_id=session.id, new_message=message, run_config=config):
            if event.error_code:
                case.log("code", f"model error: {event.error_code}", tone="bad")
    except Exception as error:  # noqa: BLE001 - an investigation must never end silently
        case.log("code", f"stopped by an error: {type(error).__name__}: {' '.join(str(error).split())}"[:500], tone="bad")
    if case.outcome == "unfinished":
        case.write_needs_human("The investigation stopped before finishing. The reason is at the end of log.txt.")
        case.outcome = "needs a human"
    case.workspace.close()
    return case.outcome


def summary(case: Investigation, models: list[str]) -> dict:
    """One line for the list of all runs. Code grades it, and the team never learns the grade."""
    guilty = answer(case.incident.name)
    theories = [theory.suspect for theory in case.theories]
    solved = case.outcome != "needs a human" and theories[-1] == guilty
    return {
        "id": case.incident.name, "date": f"{case.started:%Y-%m-%d}", "models": models,
        "seconds": round((datetime.now() - case.started).total_seconds()), "outcome": case.outcome,
        "firstIdeaRight": bool(theories) and theories[0] == guilty, "theories": len(theories), "fixRounds": case.fix_rounds, "solved": solved,
    }  # fmt: skip


def recording(case: Investigation, result: dict) -> dict:
    incident, theory = case.incident, case.theory
    return result | {
        "alarm": {"text": incident.data["alarm"]["text"], "releasedAt": incident.data["releasedAt"], "alarmAt": incident.data["alarmAt"]},
        "changes": [{"id": change["id"], "title": change["title"]} for change in incident.data["changes"]],
        "programs": incident.programs,
        "facts": {name: [fact.model_dump() for fact in case.facts.get(name, [])] for name in READERS},
        "suspect": theory.suspect if theory else None,
        "cause": theory.cause if theory else "",
        "ruledOut": [item.model_dump() for item in theory.ruled_out] if theory else [],
        "advice": theory.advice if theory else "",
        "experiments": [
            {
                "kind": item.kind, "title": item.title, "without": item.result["without"],
                **{key: item.result[key] for key in ("releasedAt", "alarmAt", "visits", "slow", "longestMs", "history")},
                # Enough to draw it: when each person got the page, how long it took, and if it was too slow.
                "dots": [[dot["from"] + dot["ms"], dot["ms"]] for dot in item.result["dots"] if "program" not in dot],
            }
            for item in case.experiments
        ],
        "repair": case.fix.what_changed if case.fix else "",
        "edits": case.edits if case.outcome == "repair ready" else [],
        "events": case.events,
    }  # fmt: skip


def publish(data: dict, result: dict, folder: Path = PUBLISHED) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    runs = folder / "runs.json"
    history = json.loads(runs.read_text(encoding="utf-8")) if runs.exists() else []
    write_json(runs, [*history, result])
    # Keep the newest run that was solved. Another run is only shown if there is nothing better.
    target = folder / f"{result['id']}.json"
    if result["solved"] or not target.exists() or not json.loads(target.read_text(encoding="utf-8"))["solved"]:
        write_json(target, data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Find and prove the cause of an outage.")
    parser.add_argument("incident", type=Path, nargs="?", help="a file from incidents/")
    parser.add_argument("--record", metavar="NAME", help="make a fresh outage and save it in incidents/")
    parser.add_argument("--publish", action="store_true", help="save the run for the website")
    parser.add_argument("--model", help="use only this Gemini model, with no backups")
    args = parser.parse_args()
    if bool(args.incident) == bool(args.record):
        parser.error("give a file from incidents/, or --record NAME")

    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)
    logging.getLogger("google_genai").setLevel(logging.ERROR)
    load_key()
    path = args.incident or INCIDENTS / f"{args.record}.json"
    if args.record:
        print(f"Making the outage {args.record}. This takes about a minute.", flush=True)
        data = record(args.record)
        if "error" in data or data["alarmAt"] is None:
            raise SystemExit(f"The outage did not work: {data.get('error', 'the alarm never rang')}")
        path.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

    incident = Incident.load(path)
    case = Investigation(incident, open_release(incident.name))
    names = [args.model] if args.model else settings.MODELS
    used = [names[0]]

    def switched(text: str) -> None:
        used.append(names[model.current])
        case.log("code", text)

    model = ModelWithBackups.gemini(names, on_switch=switched)
    outcome = asyncio.run(investigate(case, model))
    result = summary(case, list(dict.fromkeys(used)))
    if args.publish:
        publish(recording(case, result), result)
    print(f"\nResult: {outcome.upper()}\nGrade:  {'right' if result['solved'] else 'not solved'}\nFiles:  {case.folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
