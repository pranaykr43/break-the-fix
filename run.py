"""Run the whole pipeline on one piece of customer feedback.

    python run.py feedback/coupon-total-changes.md
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from google.adk.agents.run_config import RunConfig
from google.adk.models import BaseLlm
from google.adk.runners import InMemoryRunner
from google.genai import types

import bugs
from pipeline import settings
from pipeline.case import Case
from pipeline.graph import build_pipeline
from pipeline.models import ModelWithBackups, load_key
from pipeline.watcher import Watcher
from pipeline.watcher_rules import POINTS


async def run_case(case: Case, model: BaseLlm) -> str:
    """Run one case to the end. Whatever goes wrong, a human gets a clear note."""
    config = RunConfig(
        max_llm_calls=settings.MAX_MODEL_CALLS_PER_RUN,
        http_options=types.HttpOptions(timeout=settings.MODEL_TIMEOUT_SECONDS * 1000),
    )
    try:
        runner = InMemoryRunner(agent=build_pipeline(case, model), app_name="bug_pipeline")
        session = await runner.session_service.create_session(app_name="bug_pipeline", user_id="local")
        message = types.Content(role="user", parts=[types.Part(text=case.name)])
        async for event in runner.run_async(
            user_id="local", session_id=session.id, new_message=message, run_config=config
        ):
            if event.error_code:
                case.log("code", f"model error: {event.error_code}")
    except Exception as error:  # noqa: BLE001 - the case must never end silently
        case.log("code", f"stopped by an error: {type(error).__name__}: {' '.join(str(error).split())}"[:500])
    if case.outcome == "unfinished":
        case.write_needs_human("The pipeline stopped before finishing. The reason is at the end of log.txt.")
        case.outcome = "needs a human"
    case.workspace.close()
    return case.outcome


def main() -> int:
    parser = argparse.ArgumentParser(description="Turn customer feedback into a tested merge request.")
    parser.add_argument("feedback", type=Path, help="a file with the customer's message")
    parser.add_argument("--bypass", choices=sorted(POINTS), help="watcher rule to ignore for this run only")
    parser.add_argument("--reason", help="why the bypass is needed; it is written in the merge request")
    parser.add_argument("--model", help="use only this Gemini model, with no backups")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)
    logging.getLogger("google_genai").setLevel(logging.ERROR)
    load_key()
    try:
        watcher = Watcher(args.bypass, args.reason)
    except ValueError as error:
        parser.error(str(error))

    name = args.feedback.stem
    case = Case(name, args.feedback.read_text(encoding="utf-8"), watcher, workspace=bugs.open_app(name))
    names = [args.model] if args.model else settings.MODELS
    model = ModelWithBackups.gemini(names, on_switch=lambda text: case.log("code", text))
    outcome = asyncio.run(run_case(case, model))
    print(f"\nResult: {outcome.upper()}\nFiles:  {case.folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
