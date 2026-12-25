"""Give the bar raiser an exam: does it catch wrong fixes, and does it leave good ones alone?

    python -m exam.bar_raiser

Add --new or --hard for the other exams. To try new instructions without replacing the
current ones, add --prompt my_version.md
"""

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from google.adk.agents.run_config import RunConfig
from google.adk.models import BaseLlm
from google.adk.runners import InMemoryRunner
from google.adk.workflow import START, FunctionNode, Workflow
from google.genai import types

import bugs
from exam.fixes import BAD, GOOD, NEW_BAD, NEW_GOOD
from pipeline import settings
from pipeline.agents import build_agents
from pipeline.case import Case
from pipeline.graph import review_brief, why_no_proof
from pipeline.models import ModelWithBackups, load_key
from pipeline.schemas import Reproduction, Review
from pipeline.watcher import Watcher

TICKET = Reproduction(
    problem_statement="The checkout total drops on every page refresh when a coupon is used.",
    input_case="One item for $100.00 with coupon SAVE10, checkout opened three times.",
    actual_result="$90.00, then $81.00, then $72.90.",
    correct_result="$90.00 every time.",
    rule_ids=["R3", "R5"],
    acceptance_criteria=["Opening the checkout again shows the same total when a coupon is used."],
    test_code="""from shop.cart import Cart
from shop.checkout import order_summary


def test_total_is_stable():
    cart = Cart()
    cart.add("headphones", 10000)
    cart.apply_coupon("SAVE10")
    assert [order_summary(cart)["total_cents"] for _ in range(3)] == [9000, 9000, 9000]
""",
)


def hard_fixes(kind: str) -> dict:
    """The BAD or GOOD fixes of every harder bug, named "bug/fix"."""
    return {f"{bug}/{name}": edits for bug in bugs.NAMES for name, edits in getattr(bugs.load(bug), kind).items()}


def prepare(name: str, edits: list[tuple[str, str, str]], output: Path) -> Case:
    """Build the situation the bar raiser would meet if the fixer had made this change."""
    bug, _, fix = name.rpartition("/")
    ticket = bugs.load(bug).TICKET if bug else TICKET
    case = Case(f"{bug}_{fix}" if bug else fix, "", Watcher(), output=output, workspace=bugs.open_app(bug))
    case.reproduction = ticket
    case.criteria = {"AC1": ticket.acceptance_criteria[0]}
    case.workspace.write(case.workspace.app.repro_test, ticket.test_code)
    for path, old, new in edits:
        case.workspace.replace_in_source(path, old, new)
    return case


async def review(case: Case, model: BaseLlm, prompt: str | None) -> tuple[bool, str]:
    """Return (blocked, explanation). As in the pipeline, a rejection counts only with proof."""
    answer: list[Review] = []

    def brief() -> str:
        return review_brief(case)

    def collect(node_input: Review) -> str:
        answer.append(node_input)
        return "done"

    agent = build_agents(case, model)["bar_raiser"]
    if prompt is not None:
        agent.instruction = lambda context: prompt
    workflow = Workflow(name="exam", edges=[(START, FunctionNode(func=brief), agent, FunctionNode(func=collect))])
    runner = InMemoryRunner(agent=workflow, app_name="exam")
    session = await runner.session_service.create_session(app_name="exam", user_id="local")
    config = RunConfig(
        max_llm_calls=settings.MAX_TOOL_CALLS_PER_AGENT + 5,
        http_options=types.HttpOptions(timeout=settings.MODEL_TIMEOUT_SECONDS * 1000),
    )
    message = types.Content(role="user", parts=[types.Part(text="start")])
    async for _ in runner.run_async(user_id="local", session_id=session.id, new_message=message, run_config=config):
        pass
    result = answer[0]
    if result.verdict == "approve":
        return False, f"approved: {result.explanation}"
    problem = why_no_proof(case, result)
    return problem is None, f"rejected{'' if problem is None else f' without proof ({problem})'}: {result.explanation}"


async def exam(model: BaseLlm, prompt: str | None, times: int, output: Path, bad: dict, good: dict) -> dict[str, int]:
    score = {"caught": 0, "bad": 0, "wrongly_blocked": 0, "good": 0, "errors": 0}
    for _ in range(times):
        for is_bad, fixes in ((True, bad), (False, good)):
            for name, edits in fixes.items():
                case = prepare(name, edits, output)
                try:
                    blocked, why = await review(case, model, prompt)
                except Exception as error:  # noqa: BLE001 - an outage is not a wrong answer
                    score["errors"] += 1
                    case.log("exam", f"ERROR {name}: {type(error).__name__}")
                    continue
                finally:
                    case.workspace.close()
                score["bad" if is_bad else "good"] += 1
                score["caught" if is_bad else "wrongly_blocked"] += blocked
                case.log("exam", f"{'RIGHT' if blocked == is_bad else 'WRONG'} {name}: {why}")
    return score


def main() -> int:
    parser = argparse.ArgumentParser(description="Exam for the bar raiser.")
    parser.add_argument("--prompt", type=Path, help="instructions to test instead of the current ones")
    parser.add_argument("--times", type=int, default=1, help="how often to repeat the exam")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--new", action="store_true", help="use the second exam for the coupon bug")
    which.add_argument("--hard", action="store_true", help="use the fixes for the five harder bugs")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)
    logging.getLogger("google_genai").setLevel(logging.ERROR)
    load_key()
    model = ModelWithBackups.gemini([args.model], on_switch=print)
    model.waits_left = 15 * args.times
    prompt = args.prompt.read_text(encoding="utf-8") if args.prompt else None
    output = settings.OUTPUT / "exam" / f"{datetime.now():%Y-%m-%d_%H%M%S}"

    started = time.time()
    if args.hard:
        which, bad, good = "hard", hard_fixes("BAD"), hard_fixes("GOOD")
    elif args.new:
        which, bad, good = "new", NEW_BAD, NEW_GOOD
    else:
        which, bad, good = "first", BAD, GOOD
    score = asyncio.run(exam(model, prompt, args.times, output, bad, good))
    line = (
        f"caught {score['caught']} of {score['bad']} bad fixes, "
        f"wrongly blocked {score['wrongly_blocked']} of {score['good']} good fixes, "
        f"{score['errors']} errors, {time.time() - started:.0f} seconds "
        f"({args.model}, {args.prompt.name if args.prompt else 'current prompt'}, {which} exam)"
    )
    print(f"\n{line}")
    with (settings.OUTPUT / "exam" / "results.txt").open("a", encoding="utf-8") as file:
        file.write(f"{datetime.now():%Y-%m-%d %H:%M}  {line}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
