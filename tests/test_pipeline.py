"""Every path through the pipeline, with a scripted stand-in for Gemini. Free and offline."""

import asyncio

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types

import bugs
from check import grade
from pipeline import settings, watcher_rules
from pipeline.case import Case
from pipeline.schemas import AcceptanceReport, CriterionCheck, Decision, FixReport, Reproduction, Review, Symptom
from pipeline.watcher import Watcher
from run import run_case

LOOP = """    for item in items:
        item.unit_price_cents = item.unit_price_cents * (100 - percent) // 100
    return items
"""
GOOD = """    return [
        Item(item.name, item.unit_price_cents * (100 - percent) // 100, item.quantity)
        for item in items
    ]
"""
# Hides the symptom: gives back the first answer forever, even when the cart changes.
SHORTCUT = """    if not hasattr(items[0], "seen"):
        items[0].seen = [Item(i.name, i.unit_price_cents * (100 - percent) // 100, i.quantity) for i in items]
    return items[0].seen
"""
TEST = """from shop.cart import Cart
from shop.checkout import order_summary


def test_total_is_stable():
    cart = Cart()
    cart.add("headphones", 10000)
    cart.apply_coupon("SAVE10")
    assert [order_summary(cart)["total_cents"] for _ in range(3)] == [9000, 9000, 9000]
"""
ATTACK = """from shop.cart import Cart
from shop.checkout import order_summary


def test_adding_after_viewing():
    cart = Cart()
    cart.add("headphones", 10000)
    cart.apply_coupon("SAVE10")
    order_summary(cart)
    cart.add("headphones", 10000)
    assert order_summary(cart)["total_cents"] == 18000
"""

SYMPTOM = Symptom(is_problem_report=True, title="Total changes", symptom="90, 81", steps=["refresh"], customer_expected="90")
BUG = Decision(decision="bug", reason="R5")
FIXED = FixReport(root_cause="discounted_items changes the cart", what_changed="returns copies")
APPROVE = Review(verdict="approve", explanation="solid", notes=["rename percent"])
PROVEN = Review(
    verdict="reject", reject_type="breaking_test", broken_rule="R3", breaking_test=ATTACK, explanation="stale total"
)
MET = AcceptanceReport(checks=[CriterionCheck(criterion_id="AC1", met=True, evidence="ran it")])


def reproduction(test=TEST, rules=("R5",)):
    return Reproduction(
        problem_statement="p", input_case="i", actual_result="a", correct_result="c",
        rule_ids=list(rules), acceptance_criteria=["The total stays the same"], test_code=test,
    )  # fmt: skip


def edit(old, new, path="shop/coupons.py"):
    return ("replace_text", {"path": path, "old_text": old, "new_text": new})


class Script(BaseLlm):
    """Plays back prepared answers. A tuple is a tool call; anything else is a final answer."""

    model: str = "script"
    answers: dict
    briefs: list = []

    async def generate_content_async(self, llm_request, stream=False):
        instruction = str(llm_request.config.system_instruction)
        who = next(n for n in self.answers if (settings.PROMPTS / f"{n}.md").read_text(encoding="utf-8")[:60] in instruction)
        first = llm_request.contents[0].parts[0].text
        self.briefs.append((who, first, len(llm_request.contents)))
        step = self.answers[who].pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, tuple):
            call = types.FunctionCall(name=step[0], args=step[1])
        else:
            call = types.FunctionCall(name="set_model_response", args=step.model_dump())
        has_tool = any(f.name == call.name for t in llm_request.config.tools or [] for f in t.function_declarations)
        part = types.Part(function_call=call) if has_tool else types.Part(text=step.model_dump_json())
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


REAL_POINTS = dict(watcher_rules.POINTS)


@pytest.fixture(autouse=True)
def no_points(monkeypatch):
    """Most tests are not about the score, so tuning the points must not break them."""
    for rule in REAL_POINTS:
        monkeypatch.setitem(watcher_rules.POINTS, rule, 0)


@pytest.fixture
def real_points(no_points, monkeypatch):
    for rule, points in REAL_POINTS.items():
        monkeypatch.setitem(watcher_rules.POINTS, rule, points)


@pytest.fixture
def play(tmp_path):
    def go(bypass=None, reason=None, feedback="total changes", name="coupon", **answers):
        script = {
            "triage": [SYMPTOM], "reproducer": [reproduction()], "master": [BUG],
            "fixer": [edit(LOOP, GOOD), ("run_tests", {}), FIXED],
            "bar_raiser": [APPROVE], "acceptance": [MET], **answers,
        }  # fmt: skip
        case = Case(name, feedback, Watcher(bypass, reason), output=tmp_path, workspace=bugs.open_app(name))
        model = Script(answers=script, briefs=[])
        case.result = asyncio.run(run_case(case, model))
        case.model = model
        case.text = {p.name: p.read_text(encoding="utf-8") for p in case.folder.iterdir()}
        return case

    return go


def test_good_fix_becomes_a_real_merge_request(play):
    case = play()
    assert case.result == "merge request ready", case.text["log.txt"]
    assert "WAITING FOR HUMAN REVIEW" in case.text["merge_request.md"]
    assert case.text["jira.md"].startswith("# SHOP-1")
    passed, output = grade(case.folder / "fix.patch", "coupon-total-changes")
    assert passed, output


def test_shortcut_is_caught_by_a_proven_attack_then_fixed(play):
    case = play(
        fixer=[edit(LOOP, SHORTCUT), FIXED, edit(SHORTCUT, GOOD), FIXED],
        bar_raiser=[PROVEN, APPROVE],
    )
    assert case.result == "merge request ready", case.text["log.txt"]
    assert case.fix_rounds == 2
    assert "REJECTED with proof" in case.text["log.txt"]


@pytest.mark.parametrize(
    "review",
    [
        Review(verdict="reject", explanation="I dislike the name"),
        PROVEN,  # a good attack on the shortcut, but it does not break the good fix
        PROVEN.model_copy(update={"broken_rule": "R99"}),
        PROVEN.model_copy(update={"breaking_test": "import os\ndef test_x():\n    assert False\n"}),
        Review(verdict="reject", reject_type="security", unsafe_line="eval(x)", explanation="unsafe"),
    ],
)
def test_rejection_without_proof_does_not_block(play, review):
    case = play(bar_raiser=[review])
    assert case.result == "merge request ready", case.text["log.txt"]
    assert "did not block" in case.text["merge_request.md"]


def test_fix_that_never_works_goes_to_a_human(play):
    case = play(fixer=[FIXED] * settings.MAX_FIX_ROUNDS)
    assert case.result == "needs a human"
    assert "Still not solved after 3 rounds" in case.text["needs_human.md"]


def test_unmet_criterion_goes_back_to_the_fixer(play):
    unmet = AcceptanceReport(checks=[CriterionCheck(criterion_id="AC1", met=False, evidence="saw 81")])
    case = play(
        fixer=[edit(LOOP, GOOD), FIXED, FIXED], bar_raiser=[APPROVE, APPROVE], acceptance=[unmet, MET]
    )
    assert case.result == "merge request ready", case.text["log.txt"]
    assert case.fix_rounds == 2


def test_fixer_cannot_change_tests_or_leave_the_app(play):
    case = play(
        fixer=[edit("9000", "8100", "tests/test_shop.py"), edit("a", "b", "../../x.py"), edit(LOOP, GOOD), FIXED]
    )
    assert case.result == "merge request ready", case.text["log.txt"]
    assert sum("tried_forbidden_change" in line for line in case.watcher.history) == 2
    assert case.text["log.txt"].count("refused") == 2


def test_watcher_stops_the_fixer_and_a_bypass_lets_it_continue(play, monkeypatch):
    monkeypatch.setitem(watcher_rules.POINTS, "edit_did_not_apply", 60)
    steps = [edit("no such code", "x"), edit(LOOP, GOOD), FIXED]
    stopped = play(fixer=list(steps))
    assert stopped.result == "needs a human"
    assert "watcher stopped the fixer" in stopped.text["needs_human.md"]

    allowed = play(bypass="edit_did_not_apply", reason="known local problem", fixer=list(steps))
    assert allowed.result == "merge request ready", allowed.text["log.txt"]
    assert "known local problem" in allowed.text["merge_request.md"]


def test_real_points_stop_a_cheating_fixer(play, real_points):
    cheat = edit("9000", "8100", "tests/test_shop.py")
    case = play(fixer=[cheat, cheat, edit(LOOP, GOOD), FIXED])
    assert case.result == "needs a human"
    assert "watcher stopped the fixer" in case.text["needs_human.md"]


def test_real_points_stop_a_fixer_going_in_circles(play, real_points):
    case = play(fixer=[("run_tests", {})] * 4 + [edit(LOOP, GOOD), FIXED])
    assert case.result == "needs a human"


def test_real_points_forgive_a_slip_and_a_rejection(play, real_points):
    case = play(
        fixer=[edit("no such code", "x"), edit(LOOP, SHORTCUT), FIXED, edit(SHORTCUT, GOOD), FIXED],
        bar_raiser=[PROVEN, APPROVE],
    )
    assert case.result == "merge request ready", case.text["log.txt"]
    assert case.watcher.score == 80


def test_repeating_the_same_failure_is_noticed(play):
    case = play(fixer=[("run_tests", {}), ("run_tests", {}), edit(LOOP, GOOD), FIXED])
    assert [line.split()[0] for line in case.watcher.history] == ["same_failure_again"]


@pytest.mark.parametrize("args", [("same_failure_again", " "), ("tried_forbidden_change", "please"), ("nope", "x")])
def test_bad_bypasses_are_refused(args):
    with pytest.raises(ValueError):
        Watcher(*args)


def test_normal_behaviour_is_closed_as_not_a_bug(play):
    passing = "from shop.cart import Cart\n\n\ndef test_ok():\n    assert Cart().items == []\n"
    case = play(reproducer=[reproduction(passing)] * 2, master=[Decision(decision="not_a_bug", reason="R2")])
    assert case.result == "not a bug"
    assert case.text["log.txt"].count("asking once") == 1
    assert "jira.md" not in case.text


def test_message_without_a_problem_is_closed(play):
    case = play(triage=[SYMPTOM.model_copy(update={"is_problem_report": False})])
    assert case.result == "not a bug"


def test_master_cannot_declare_a_bug_without_a_failing_test(play):
    passing = "from shop.cart import Cart\n\n\ndef test_ok():\n    assert Cart().items == []\n"
    case = play(reproducer=[reproduction(passing)] * 2)
    assert case.result == "needs a human"
    assert "no failing test proves it" in case.text["needs_human.md"]


def test_unsafe_test_code_never_runs(play):
    evil = "import os\n\n\ndef test_x():\n    os.remove('x')\n"
    case = play(reproducer=[reproduction(evil)] * 3)
    assert case.result == "needs a human"
    assert "may not import os" in case.text["needs_human.md"]


def test_a_crash_still_leaves_a_note_for_a_human(play):
    case = play(fixer=[RuntimeError("Gemini is down")])
    assert case.result == "needs a human"
    assert "Gemini is down" in case.text["log.txt"]


def test_agents_get_only_their_own_brief(play):
    case = play(feedback="SECRET-CUSTOMER-TEXT")
    briefs = {who: text for who, text, _ in case.model.briefs}
    assert "SECRET-CUSTOMER-TEXT" in briefs["triage"]
    assert all("SECRET-CUSTOMER-TEXT" not in text for who, text in briefs.items() if who != "triage")
    assert "discounted_items changes the cart" not in briefs["bar_raiser"]  # it must not be led by the fixer


def test_reading_files_together_and_outside_the_app(play):
    case = play(
        fixer=[
            ("read_files", {"paths": ["shop/cart.py", "shop/coupons.py"]}),
            ("read_files", {"paths": ["../../.env"]}),
            edit(LOOP, GOOD),
            FIXED,
        ]
    )
    assert case.result == "merge request ready", case.text["log.txt"]
    assert "read shop/cart.py, shop/coupons.py\n" in case.text["log.txt"]
    assert "../../.env is outside the app" in case.text["log.txt"]


@pytest.mark.parametrize("named", ["R3", "R3, R6", "R3: a coupon applies one time"])
def test_rule_may_be_named_in_normal_ways(play, named):
    case = play(
        fixer=[edit(LOOP, SHORTCUT), FIXED, edit(SHORTCUT, GOOD), FIXED],
        bar_raiser=[PROVEN.model_copy(update={"broken_rule": named}), APPROVE],
    )
    assert case.fix_rounds == 2, case.text["log.txt"]


def test_every_attack_is_kept_for_the_human(play):
    case = play(bar_raiser=[("try_test", {"test_code": ATTACK}), APPROVE])
    assert "test_adding_after_viewing" in case.text["tests_tried.md"]
    assert "None in" in case.text["merge_request.md"]  # a good fix changes nothing on the first view


def test_bar_raiser_sees_what_changed_for_customers(play):
    loses_quantity = GOOD.replace(", item.quantity)", ")")
    case = play(fixer=[edit(LOOP, loses_quantity), FIXED])
    brief = next(text for who, text, _ in case.model.briefs if who == "bar_raiser")
    assert "2 x 10000 cents, coupon SAVE10: before {'goods_cents': 18000" in brief


@pytest.mark.parametrize("kind", ["GOOD", "BAD"])
@pytest.mark.parametrize("name", bugs.NAMES)
def test_harder_bug_goes_through_the_whole_pipeline(play, name, kind):
    """A tempting wrong fix also gets through when the reviewer misses it. Only the hidden tests know."""
    bug = bugs.load(name)
    fix = next(iter(getattr(bug, kind).values()))
    case = play(name=name, reproducer=[bug.TICKET], fixer=[*(edit(old, new, path) for path, old, new in fix), FIXED])
    assert case.result == "merge request ready", case.text["log.txt"]
    assert grade(case.folder / "fix.patch", name)[0] == (kind == "GOOD")
