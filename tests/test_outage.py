"""Every path through an investigation, with a scripted stand-in for Gemini and for most replays. Free and offline."""

import asyncio
import json
from pathlib import Path

import pytest
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types

import investigate
from outage import release
from outage.agents import PROMPTS
from outage.incident import Incident
from outage.investigation import Investigation
from outage.replay import _small_edits
from outage.replay import replay as real_replay
from outage.schemas import Fact, Findings, Innocent, Theory
from pipeline.case import CaseFile
from pipeline.schemas import FixReport

INCIDENTS = {path.stem: Incident.load(path) for path in sorted((Path(__file__).parent.parent / "incidents").glob("*.json"))}
INSIGHTS = "src/services/insights-service.js"
SCHEMA = "src/db/schema.sql"
SESSIONS = "CREATE TABLE IF NOT EXISTS sessions ("
INDEX = f"CREATE INDEX IF NOT EXISTS idx_audit_aggregate ON audit_log(aggregate_id);\n\n{SESSIONS}"
FIXED = FixReport(root_cause="no index", what_changed="Added an index.")


def fact(text="Pages got slow.", *sources):
    return Fact(text=text, sources=list(sources) or ["T1"])


def theory(suspect, **extra):
    because = [fact("The query is slow.", "A4")]
    return Theory(suspect=suspect, cause="It reads the whole log.", because=because, advice="Test with years of data.", **extra)


def edit(path, old, new):
    return ("replace_text", {"path": path, "old_text": old, "new_text": new})


class Script(BaseLlm):
    """Plays back prepared answers. A tuple is a tool call; anything else is a final answer."""

    model: str = "script"
    answers: dict
    briefs: dict = {}

    async def generate_content_async(self, llm_request, stream=False):
        instruction = str(llm_request.config.system_instruction)
        who = next(name for name in self.answers if (PROMPTS / f"{name}.md").read_text(encoding="utf-8")[:60] in instruction)
        self.briefs.setdefault(who, []).append(json.dumps([content.model_dump(mode="json") for content in llm_request.contents]))
        step = self.answers[who].pop(0)
        if isinstance(step, tuple):
            part = types.Part(function_call=types.FunctionCall(name=step[0], args=step[1]))
        else:
            part = types.Part(text=step.model_dump_json())
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


class Replay:
    """The alarm rings unless the guilty suspect is left out or `repaired` says yes."""

    def __init__(self, guilty="C2", repaired=lambda edits, history: True, rings=True, same=True, error=None):
        self.guilty, self.repaired, self.rings, self.same, self.error = guilty, repaired, rings, same, error
        self.calls = []

    def __call__(self, case, *, without=None, edits=None, history=None):
        self.calls.append((without, bool(edits), history))
        if edits and self.error:
            return {"error": self.error}
        quiet = without == self.guilty or bool(edits and self.repaired(edits, history or 0))
        return {
            "without": without, "history": history or 1000, "releasedAt": 5000, "alarmAt": None if quiet or not self.rings else 15000,
            "visits": 40, "slow": 0 if quiet else 6, "longestMs": 90 if quiet else 1200, "dots": [],
            "pages": [{"role": "admin", "address": "/dashboard", "same": self.same}] if edits else None,
        }  # fmt: skip


@pytest.fixture
def run(tmp_path):
    def go(name, detective, repairer=(), readers=None, replay=None):
        incident = INCIDENTS[name]
        case = Investigation(incident, release.open_release(name), tmp_path)
        found = {"graph_reader": [Findings(facts=[fact()])], "log_reader": [Findings(facts=[fact("One query is slow.", "A4")])],
                 "change_reader": [Findings(facts=[fact("C2 searches the audit log.", "C2")])]}  # fmt: skip
        model = Script(answers=found | (readers or {}) | {"detective": list(detective), "repairer": list(repairer)}, briefs={})
        case.replay = replay or Replay()
        asyncio.run(investigate.investigate(case, model, case.replay))
        case.briefs = model.briefs
        return case

    return go


def said(case):
    return "\n".join(f"{event['who']}: {event['what']}" for event in case.events)


@pytest.mark.parametrize("name", INCIDENTS)
def test_evidence_names_no_answer_and_the_code_holds_no_spoilers(name):
    incident = INCIDENTS[name]
    assert release.answer(name) in incident.suspects
    assert "suspect" not in incident.data
    workspace = release.open_release(name)
    try:
        assert not [file for file in workspace.files() if "outage" in file or "/lab" in file]
        everything = "\n".join(workspace.read(file) for file in workspace.files())
        assert "idx_audit_aggregate" not in everything or name == "report-program"
    finally:
        workspace.close()


def test_guilty_change_is_found_and_repaired(run):
    case = run("change-counts", [("show_changes", {"ids": ["C2"]}), theory("C2")], [edit(SCHEMA, SESSIONS, INDEX), FIXED])
    assert case.outcome == "repair ready", said(case)
    assert case.replay.calls == [(None, False, None), ("C2", False, 1000), (None, True, 1000), (None, True, 2000)]
    assert [(edit[0], INDEX in edit[2]) for edit in case.edits] == [(SCHEMA, True)]
    report = (case.folder / "incident_report.md").read_text(encoding="utf-8")
    assert "+CREATE INDEX IF NOT EXISTS idx_audit_aggregate" in report
    assert "The query is slow. (A4)" in report
    assert (case.folder / "fix.patch").exists()


def test_readers_see_only_their_own_evidence(run):
    briefs = run("report-program", [theory("DeskReport/1.4")], replay=Replay("DeskReport/1.4")).briefs
    graph, log, changes = (briefs[name][0] for name in ("graph_reader", "log_reader", "change_reader"))
    assert "DeskReport/1.4: 4" in graph and "audit_log" not in graph
    assert "slow request" in log and "DeskReport" not in log
    assert "countChanges" in changes and "ALARM" not in changes


def test_innocent_release_ends_without_a_code_change(run):
    innocent = [Innocent(suspect="C2", why="It has an index.")]
    case = run("report-program", [theory("DeskReport/1.4", ruled_out=innocent)], replay=Replay("DeskReport/1.4"))
    assert case.outcome == "cause found, not the release", said(case)
    report = (case.folder / "incident_report.md").read_text(encoding="utf-8")
    assert "No code was changed" in report and "C2: It has an index." in report


def test_wrong_theory_is_caught_by_the_experiment(run):
    case = run("change-counts", [theory("C1"), theory("C2")], [edit(SCHEMA, SESSIONS, INDEX), FIXED])
    assert case.outcome == "repair ready", said(case)
    assert "without C1, and the alarm still rang" in case.briefs["detective"][1]


def test_cleared_suspect_is_not_tested_twice(run):
    case = run("report-program", [theory("C2"), theory("C2"), theory("DeskReport/1.4")], replay=Replay("DeskReport/1.4"))
    assert case.outcome == "cause found, not the release", said(case)
    assert [call[0] for call in case.replay.calls] == [None, "C2", "DeskReport/1.4"]
    assert "Name one of these:\\n- C1" in case.briefs["detective"][1] and "\\n- C2: change" not in case.briefs["detective"][1]


def test_team_stops_when_no_theory_survives(run):
    case = run("change-counts", [theory("C1"), theory("C9"), theory("C3")])
    assert case.outcome == "needs a human"
    note = (case.folder / "needs_human.md").read_text(encoding="utf-8")
    assert "No theory survived" in note and "C1: It reads the whole log." in note


def test_claims_without_a_real_source_are_dropped(run):
    invented = Findings(facts=[fact("Pages got slow.", "T4"), fact("A hacker attacks.", "T99"), Fact(text="No source.", sources=[])])
    case = run("change-counts", [theory("unknown")], readers={"graph_reader": [invented]})
    assert [item.text for item in case.facts["graph_reader"]] == ["Pages got slow."]
    assert "hacker" not in case.briefs["detective"][0]
    assert case.outcome == "needs a human"


def test_outage_that_cannot_be_repeated_is_not_guessed(run):
    case = run("change-counts", [], replay=Replay(rings=False))
    assert case.outcome == "needs a human"
    assert len(case.replay.calls) == 2
    assert "detective" not in case.briefs


@pytest.mark.parametrize(
    ("replay", "problem"),
    [
        (Replay(repaired=lambda edits, history: history < 2000), "twice as many years"),
        (Replay(same=False), "/dashboard for admin"),
        (Replay(error="the release failed: Unexpected token"), "Unexpected token"),
    ],
)
def test_bad_repairs_go_back_and_then_to_a_human(run, replay, problem):
    limit = "LIMIT 100`).all()"
    steps = [edit(INSIGHTS, limit, "LIMIT 99`).all()"), FIXED, FIXED, FIXED]
    case = run("change-counts", [theory("C2")], steps, replay=replay)
    assert case.outcome == "needs a human", said(case)
    assert problem in case.briefs["repairer"][-1]
    assert "The cause is proven, but there is no good repair" in said(case)


def test_repair_that_harms_the_database_goes_back_with_the_reason(run):
    """This happened: one repair put its index above the table, another one wrote over an index."""
    old = "CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);"
    index = "CREATE INDEX IF NOT EXISTS idx_audit_aggregate ON audit_log(aggregate_id);"
    replay = Replay()

    def check_first(name, **change):
        harmful = change.get("edits") and old not in change["edits"][0][2]
        return real_replay(name, edits=change["edits"], history=1000) if harmful else replay(name, **change)

    steps = [edit(SCHEMA, old, index), FIXED, edit(SCHEMA, index, f"{old}\n{index}"), FIXED]
    case = run("change-counts", [theory("C2")], steps, replay=check_first)
    assert "removes or changes parts of the database that were there: index idx_sessions_expiry" in case.briefs["repairer"][2]
    assert case.outcome == "repair ready", said(case)
    assert case.fix_rounds == 2


def test_every_try_gets_its_own_tool_budget(run, monkeypatch):
    monkeypatch.setattr("pipeline.settings.MAX_TOOL_CALLS_PER_AGENT", 2)
    look = ("read_files", {"paths": [SCHEMA]})
    case = run("change-counts", [theory("C2")], [look, look, look, FIXED, edit(SCHEMA, SESSIONS, INDEX), FIXED])
    assert "Tool limit reached" in case.briefs["repairer"][3]
    assert case.outcome == "repair ready", said(case)
    assert case.fix_rounds == 2


def test_repair_cannot_reach_files_through_the_database(run):
    attack = f"ATTACH DATABASE 'C:/stolen.db' AS other;\n{SESSIONS}"
    case = run("change-counts", [theory("C2")], [edit(SCHEMA, SESSIONS, attack), FIXED, FIXED, FIXED])
    assert "refused: Not allowed here: ATTACH" in said(case)
    assert case.outcome == "needs a human"


def test_database_explains_queries_but_never_runs_them(run):
    asked = ("EXPLAIN QUERY PLAN SELECT * FROM audit_log WHERE aggregate_id = ?", "CREATE INDEX x ON audit_log(aggregate_id)", "SELECT nonsense", "")
    case = run("change-counts", [*(("explain_query", {"sql": sql}) for sql in asked), theory("unknown")])
    last = case.briefs["detective"][-1]
    assert "SCAN audit_log" in last and "change src/db/schema.sql first" in last and "no such column" in last


def test_runs_of_the_same_second_get_a_folder_each(tmp_path):
    folders = {CaseFile("coupon", tmp_path).folder for _ in range(20)}
    assert len(folders) == 20 and all(folder.is_dir() for folder in folders)


@pytest.mark.alone
def test_a_real_outage_is_solved_for_real(run):
    """The whole way with real replays: a wrong idea, the right one, and the index."""
    case = run("change-counts", [theory("C2")], [edit(SCHEMA, SESSIONS, INDEX), FIXED], replay=real_replay)
    assert case.outcome == "repair ready", said(case)
    kinds = [(item.kind, item.rang) for item in case.experiments]
    assert kinds == [("unchanged", True), ("without", False), ("repair", False), ("more_history", False)]
    result = investigate.summary(case, ["script"])
    assert result["solved"] and result["firstIdeaRight"]
    data = investigate.recording(case, result)
    assert len(data["experiments"][0]["dots"]) > 10
    assert "C:\\" not in json.dumps(data)


def test_edits_are_small_and_appear_once():
    old = "a\nx\nb\nx\nc\n"
    pairs = _small_edits(old, "a\nx\nb\ny\nc\n")
    text = old
    for before, after in pairs:
        assert text.count(before) == 1
        text = text.replace(before, after)
    assert text == "a\nx\nb\ny\nc\n"
    assert _small_edits("", "new\n") is None


def test_best_run_is_kept_and_every_run_is_counted(tmp_path):
    for solved in (False, True, False):
        result = {"id": "x", "solved": solved}
        investigate.publish(result, result, tmp_path)
    assert json.loads((tmp_path / "x.json").read_text())["solved"]
    assert [item["solved"] for item in json.loads((tmp_path / "runs.json").read_text())] == [False, True, False]
