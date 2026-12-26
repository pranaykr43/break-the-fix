"""How an outage is investigated: agents think, code experiments and decides.

    three readers, side by side     each writes down facts from one kind of evidence
    detective                       names one suspect
    code                            leaves the suspect out and plays the outage again
    repairer                        only if the suspect is a change
    code                            plays it again with the repair, and once more with twice the history
"""

import asyncio
from collections.abc import Callable

from google.adk.agents.context import Context
from google.adk.models import BaseLlm
from google.adk.workflow import START, FunctionNode, JoinNode, Workflow

from outage.agents import READERS, build_agents
from outage.investigation import Experiment, Investigation
from outage.replay import edits_between
from outage.replay import replay as play_again
from outage.schemas import Fact, Findings, Theory
from pipeline import settings
from pipeline.schemas import FixReport

MAX_THEORIES = 3


def build_investigation(case: Investigation, model: BaseLlm, replay: Callable[..., dict] = play_again) -> Workflow:
    agents = build_agents(case, model)
    incident, workspace, watcher = case.incident, case.workspace, case.watcher

    async def experiment(kind: str, title: str, **change) -> Experiment | str:
        """Play the outage again. Returns what happened, or a text if it could not be played."""
        result = await asyncio.to_thread(replay, incident.name, history=change.pop("history", case.history), **change)
        if "error" in result:
            case.log("code", f"{title}: it could not be played. {result['error'].splitlines()[-1]}", tone="bad")
            return result["error"]
        done = Experiment(kind, title, result)
        case.experiments.append(done)
        case.log("code", f"{title}: {done.summary}.", tone="bad" if done.rang else "good")
        return done

    def honest(facts: list[Fact], who: str) -> list[Fact]:
        """No source, no fact."""
        kept = [fact for fact in facts if fact.sources and all(incident.knows(source) for source in fact.sources)]
        if len(kept) < len(facts):
            case.log("code", f"{len(facts) - len(kept)} claims of the {who.replace('_', ' ')} have no real source and are left out.", tone="bad")
        return kept

    # --- 1. read the evidence, side by side ---

    def ring() -> str:
        case.log("code", f"{incident.data['alarm']['text']}. Three readers start at once.", tone="bad")
        return "start"

    def give_graph() -> str:
        return f"Two seconds in each line. A page is too slow above half a second.\n{incident.graph()}"

    def give_log() -> str:
        return incident.log()

    def give_changes() -> str:
        return f"The changes in version 2.1:\n\n{incident.release()}"

    async def repeat_outage() -> str:
        for title in ("The same outage again, nothing changed", "Once more, nothing changed"):
            first = await experiment("unchanged", title)
            if not isinstance(first, str) and first.rang:
                case.history = first.result["history"]
                return "yes"
        return "no"

    def write_down(name: str) -> FunctionNode:
        def write_down_facts(node_input: Findings) -> str:
            case.facts[name] = honest(node_input.facts, name)
            for fact in case.facts[name]:
                case.log(name, f"{fact.text} ({', '.join(fact.sources)})")
            return "done"

        return FunctionNode(func=write_down_facts, name=f"{name}_done")

    def after_reading(ctx: Context, node_input: dict) -> str:
        if node_input["repeat_outage"] != "yes":
            ctx.route = "human"
            return "The outage could not be repeated here, so no theory can be tested."
        ctx.route = "think"
        return detective_brief()

    # --- 2. name a suspect, and test the idea ---

    def detective_brief(problem: str = "") -> str:
        facts = "\n\n".join(
            f"Facts from the {name.replace('_', ' ')}:\n" + ("\n".join(f"- {fact.text} ({', '.join(fact.sources)})" for fact in found) or "- none")
            for name, found in sorted(case.facts.items(), key=lambda item: READERS.index(item[0]))
        )
        brief = (
            f"{incident.data['alarm']['text']}. {incident.times}\n\n{facts}\n\n"
            f"The suspects. Name one of these:\n{incident.describe(case.open_suspects)}"
        )
        if case.cleared:
            tested = "\n".join(f"- Without {name}: {result}" for name, result in case.cleared.items())
            brief += f"\n\nProven innocent, because the alarm also rang without them:\n{tested}\nThe real cause has to explain that too."
        return brief + (f"\n\nYour last answer was wrong:\n{problem}" if problem else "")

    def think_again(ctx: Context, problem: str) -> str:
        if len(case.theories) >= MAX_THEORIES:
            ctx.route = "human"
            return f"No theory survived its test after {MAX_THEORIES} tries. Last problem: {problem}"
        ctx.route = "think"
        return detective_brief(problem)

    async def after_theory(ctx: Context, node_input: Theory) -> str:
        case.theories.append(node_input)
        node_input.because = honest(node_input.because, "detective")
        suspect = node_input.suspect = node_input.suspect.strip()
        if suspect.lower() == "unknown":
            ctx.route = "human"
            return f"The detective found no suspect. {node_input.cause}"
        if suspect not in incident.suspects:
            case.log("code", f"There is no suspect called {suspect}.", tone="bad")
            return think_again(ctx, f"{suspect} is not one of the suspects: {', '.join(case.open_suspects)}")
        if suspect in case.cleared:
            case.log("code", f"The detective names {suspect} again, but a test already cleared it.", tone="bad")
            return think_again(ctx, f"{suspect} is already proven innocent. Still open: {', '.join(case.open_suspects)}")
        case.log("detective", f"Suspects {case.suspect_text()}. {node_input.cause}")
        tested = await experiment("without", f"The same outage without {suspect}", without=suspect)
        if isinstance(tested, str):
            ctx.route = "human"
            return f"The theory about {suspect} could not be tested: {tested}"
        if tested.rang:
            case.cleared[suspect] = tested.summary
            return think_again(ctx, f"The outage was played again without {suspect}, and the alarm still rang. So {suspect} is not the cause.")
        case.log("code", f"Without {suspect} there is no outage. The cause is proven.", tone="good")
        if suspect in incident.programs:
            ctx.route = "people"
            return "The cause is proven, and it is not the release. People decide what to do about the program."
        ctx.route = "repair"
        return repair_brief()

    # --- 3. repair it, and test the repair ---

    def repair_brief(problem: str = "") -> str:
        theory = case.theory
        change = incident.release([theory.suspect])
        brief = f"The cause, proven by an experiment: {case.suspect_text()}\n{theory.cause}\n\nThe change that did it:\n{change}"
        if problem:
            brief += f"\n\nYour changes so far:\n{workspace.diff() or 'none'}\n\nThis is still wrong:\n{problem}"
        return brief

    def repair_again(ctx: Context, problem: str) -> str:
        if watcher.stopped or case.fix_rounds >= settings.MAX_FIX_ROUNDS:
            ctx.route = "human"
            return f"The cause is proven, but there is no good repair after {case.fix_rounds} rounds. Last problem: {problem}"
        ctx.route = "repair"
        return repair_brief(problem)

    async def after_repair(ctx: Context, node_input: FixReport) -> str:
        case.fix = node_input
        case.fix_rounds += 1
        if not workspace.changed_files():
            return repair_again(ctx, "No code was changed.")
        case.log("repairer", node_input.what_changed, workspace.diff())
        case.edits = edits_between(workspace.original, workspace.root, workspace.changed_files())
        for kind, title, history in (
            ("repair", "The same outage with the repair", case.history),
            ("more_history", "With the repair and twice as many years of history", case.history * 2),
        ):
            tested = await experiment(kind, title, edits=case.edits, history=history)
            if isinstance(tested, str):
                return repair_again(ctx, f"The clinic could not run with your repair:\n{tested}")
            if tested.rang:
                return repair_again(ctx, f"{title}: {tested.summary}. The alarm still rings.")
            if other := [page for page in tested.result["pages"] if not page["same"]]:
                names = ", ".join(f"{page['address']} for {page['role']}" for page in other)
                case.log("code", f"The repair changed what people see: {names}.", tone="bad")
                return repair_again(ctx, f"The pages must show exactly the same as before the repair, only faster. These pages differ: {names}")
        case.log("code", "The pages show the same as before, only faster.", tone="good")
        ctx.route = "ready"
        return "The repair is tested and waits for a human."

    # --- the ways it can end ---

    def hand_over_repair(node_input: str) -> str:
        case.write_report(node_input)
        case.log("code", node_input, tone="good")
        case.outcome = "repair ready"
        return case.outcome

    def hand_over_cause(node_input: str) -> str:
        case.write_report(node_input)
        case.log("code", node_input, tone="good")
        case.outcome = "cause found, not the release"
        return case.outcome

    def needs_human(node_input: str) -> str:
        case.write_needs_human(node_input)
        case.log("code", f"Handed to a human. {node_input.splitlines()[0]}", tone="bad")
        case.outcome = "needs a human"
        return case.outcome

    steps = {
        function.__name__: FunctionNode(func=function)
        for function in (
            ring, give_graph, give_log, give_changes, repeat_outage, after_reading, after_theory, after_repair,
            hand_over_repair, hand_over_cause, needs_human,
        )
    }  # fmt: skip
    done = {name: write_down(name) for name in READERS}
    everything = JoinNode(name="everything")
    human = steps["needs_human"]

    return Workflow(
        name="outage_investigation",
        edges=[
            (START, steps["ring"]),
            (steps["ring"], steps["give_graph"], agents["graph_reader"], done["graph_reader"], everything),
            (steps["ring"], steps["give_log"], agents["log_reader"], done["log_reader"], everything),
            (steps["ring"], steps["give_changes"], agents["change_reader"], done["change_reader"], everything),
            (steps["ring"], steps["repeat_outage"], everything),
            (everything, steps["after_reading"]),
            (steps["after_reading"], {"think": agents["detective"], "human": human}),
            (agents["detective"], steps["after_theory"]),
            (steps["after_theory"], {"think": agents["detective"], "repair": agents["repairer"], "people": steps["hand_over_cause"], "human": human}),
            (agents["repairer"], steps["after_repair"]),
            (steps["after_repair"], {"repair": agents["repairer"], "ready": steps["hand_over_repair"], "human": human}),
        ],
    )
