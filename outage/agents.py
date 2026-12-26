"""The five agents that investigate an outage. Each sees only what its job needs.

    graph_reader   no tools: gets the graph and nothing else
    log_reader     no tools: gets the log and what the alarm saved
    change_reader  no tools: gets the changes of the release
    detective      read files, ask how the database runs a query
    repairer       the same, and change the app's code
"""

import json
import re
from pathlib import Path

from google.adk.agents import Agent
from google.adk.models import BaseLlm

from outage.investigation import Investigation
from outage.schemas import Findings, Theory
from pipeline.agents import _FixerTools, _Tools
from pipeline.schemas import FixReport

PROMPTS = Path(__file__).parent / "prompts"
READERS = ("graph_reader", "log_reader", "change_reader")
EXPLAINABLE = {"SELECT", "WITH", "INSERT", "UPDATE", "DELETE"}
EXPLAIN = """
const { openDatabase } = require('./src/db');
const db = openDatabase(':memory:');
try {
  const sql = process.argv[1];
  const values = new Array((sql.match(/\\?/g) || []).length).fill(null);
  console.log(JSON.stringify({ plan: db.prepare(`EXPLAIN QUERY PLAN ${sql}`).all(...values).map((row) => row.detail) }));
} catch (error) { console.log(JSON.stringify({ error: error.message })); }
"""


class _OutageTools:
    tries = 0

    def _use(self, what: str, action, code: str = ""):
        # A new try gets a new budget. Otherwise a second try could do nothing at all.
        tries = len(self.case.theories) + self.case.fix_rounds
        if tries != self.tries:
            self.tries, self.calls = tries, 0
        return super()._use(what, action, code)

    def explain_query(self, sql: str) -> dict:
        """Ask the database how it would run a query with the tables and indexes in src/db/schema.sql as it is now.

        SCAN reads a whole table, SEARCH jumps to the right rows. This only explains: it changes nothing.

        Args:
            sql: One complete query, with ? for each value.
        """
        sql = re.sub(r"^\s*EXPLAIN\s+(QUERY\s+PLAN\s+)?", "", sql, flags=re.IGNORECASE)

        def action():
            if (sql.split() or [""])[0].upper() not in EXPLAINABLE:
                raise ValueError("Only SELECT, INSERT, UPDATE and DELETE can be explained. To add an index, change src/db/schema.sql first.")
            code, output = self.case.workspace.app.run_script(self.case.workspace.root, EXPLAIN, sql)
            return json.loads(output) if code == 0 and output else {"error": output[-300:]}

        return self._use(f"ask how the database runs {' '.join(sql.split())}", action)


class _DetectiveTools(_OutageTools, _Tools):
    def show_changes(self, ids: list[str]) -> dict:
        """Show the exact code of some changes in the release.

        Args:
            ids: The ids of the changes, such as C1.
        """
        known = [key for key in ids if key in self.case.incident.changes]
        return self._use(f"look at {', '.join(ids)}", lambda: {"changes": self.case.incident.release(known) if known else "no such change"})


class _RepairTools(_OutageTools, _FixerTools):
    pass


def build_agents(case: Investigation, model: BaseLlm) -> dict[str, Agent]:
    def agent(name: str, answer, tools=()) -> Agent:
        text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
        return Agent(
            name=name, model=model, instruction=lambda context: text, output_schema=answer, tools=list(tools), include_contents="none",
        )  # fmt: skip

    detective, repairer = _DetectiveTools(case, "detective"), _RepairTools(case, "repairer")
    return {
        **{name: agent(name, Findings) for name in READERS},
        "detective": agent("detective", Theory, [detective.show_changes, detective.list_files, detective.read_files, detective.explain_query]),
        "repairer": agent("repairer", FixReport, [repairer.list_files, repairer.read_files, repairer.replace_text, repairer.explain_query]),
    }
