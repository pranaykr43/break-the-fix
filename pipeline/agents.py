"""The six agents. Each gets only the tools its job needs.

    triage      no tools: customer text is untrusted, so it can trigger nothing
    reproducer  read files
    master      no tools
    fixer       read files, change the app's code, run tests
    bar_raiser  read files, try a test on a copy
    acceptance  read files, try a test on a copy
"""

import re

from google.adk.agents import Agent
from google.adk.models import BaseLlm, LlmResponse
from google.genai import types

from pipeline import settings
from pipeline.apps import NotAllowed
from pipeline.case import Case
from pipeline.schemas import AcceptanceReport, Decision, FixReport, Reproduction, Review, Symptom

OUTCOMES = {0: "passed", 1: "failed", 2: "could not run"}


def _instruction(name: str):
    """Read the prompt fresh each run. A function stops ADK treating {braces} as variables."""
    text = (settings.PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    return lambda context: text


class _Tools:
    """One agent's tools. Every use is logged and counted."""

    def __init__(self, case: Case, who: str) -> None:
        self.case = case
        self.who = who
        self.calls = 0
        self.last_failure = ""

    def _use(self, what: str, action, code: str = ""):
        self.calls += 1
        if self.calls > settings.MAX_TOOL_CALLS_PER_AGENT:
            return {"error": "Tool limit reached. Give your final answer now."}
        try:
            result = action()
        except (NotAllowed, ValueError) as error:
            self.case.log(self.who, f"{what} -> refused: {error}")
            return {"error": str(error)}
        outcome = result.get("result") if isinstance(result, dict) else None
        self.case.log(self.who, f"{what}: {outcome}" if outcome in OUTCOMES.values() else what, code)
        return result

    def list_files(self) -> dict:
        """List every file in the app."""
        return self._use("list files", lambda: {"files": self.case.workspace.files()})

    def read_files(self, paths: list[str]) -> dict:
        """Read several files at once. Ask for every file you need in one call.

        Args:
            paths: Paths inside the app, exactly as list_files shows them.
        """
        return self._use(f"read {', '.join(paths)}", lambda: {path: self.case.workspace.read(path) for path in paths})

    def try_test(self, test_code: str) -> dict:
        """Run a test file against the current code, on a throwaway copy.

        Args:
            test_code: A complete test file, written as your brief explains.
        """

        def action():
            code, output = self.case.workspace.try_test(test_code)
            self.case.save_tried_test(self.who, _outcome(code), test_code)
            return {"result": _outcome(code), "output": output}

        return self._use("try a test", action, test_code)


class _FixerTools(_Tools):
    def replace_text(self, path: str, old_text: str, new_text: str) -> dict:
        """Change the app's code by replacing one piece of text in one file.

        Args:
            path: A source file, exactly as list_files shows it. Tests and docs cannot be changed.
            old_text: The exact existing text, including spaces. It must appear once in the file.
            new_text: The text to put in its place.
        """
        watcher, workspace = self.case.watcher, self.case.workspace

        def action():
            before = workspace.changed_files()
            try:
                workspace.replace_in_source(path, old_text, new_text)
            except NotAllowed:
                self.case.log("watcher", watcher.record("tried_forbidden_change", path))
                raise
            except ValueError:
                self.case.log("watcher", watcher.record("edit_did_not_apply", path))
                raise
            after = workspace.changed_files()
            if before and len(after) > len(before):
                self.case.log("watcher", watcher.record("changed_another_file", path))
            return {"result": f"{path} changed."}

        return self._use(f"change {path}", action)

    def run_tests(self) -> dict:
        """Run all the tests, including the one that shows the bug."""

        def action():
            code, output = self.case.workspace.run_tests()
            if code != 0:
                failure = re.sub(r"in \d+\.\d+s", "", output)
                if failure == self.last_failure:
                    self.case.log("watcher", self.case.watcher.record("same_failure_again"))
                self.last_failure = failure
            return {"result": _outcome(code), "output": output}

        return self._use("run tests", action)


def _outcome(code: int) -> str:
    return OUTCOMES.get(code, OUTCOMES[2])


def _stop_fixer_when_told(case: Case):
    """Before each model call, check whether the watcher has stopped the fixer."""

    def callback(callback_context, llm_request):
        if not case.watcher.stopped:
            return None
        report = FixReport(root_cause="Not confirmed.", what_changed="Stopped by the watcher before finishing.")
        return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=report.model_dump_json())]))

    return callback


def build_agents(case: Case, model: BaseLlm) -> dict[str, Agent]:
    def agent(name: str, answer, tools=(), **extra) -> Agent:
        return Agent(
            name=name,
            model=model,
            instruction=_instruction(name),
            output_schema=answer,
            tools=list(tools),
            include_contents="none",  # each agent sees only its own brief, not the others' chat
            **extra,
        )

    reproducer, fixer = _Tools(case, "reproducer"), _FixerTools(case, "fixer")
    raiser, checker = _Tools(case, "bar_raiser"), _Tools(case, "acceptance")
    return {
        "triage": agent("triage", Symptom),
        "reproducer": agent("reproducer", Reproduction, [reproducer.list_files, reproducer.read_files]),
        "master": agent("master", Decision),
        "fixer": agent(
            "fixer",
            FixReport,
            [fixer.list_files, fixer.read_files, fixer.replace_text, fixer.run_tests],
            before_model_callback=_stop_fixer_when_told(case),
        ),
        "bar_raiser": agent("bar_raiser", Review, [raiser.list_files, raiser.read_files, raiser.try_test]),
        "acceptance": agent("acceptance", AcceptanceReport, [checker.list_files, checker.read_files, checker.try_test]),
    }
