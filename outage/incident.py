"""The evidence of one outage, as the readers get to see it.

Every line has an id (T for the graph, L for the log, A for what the alarm saved, C for changes).
An agent must name the ids behind each fact, and code checks that they exist.
"""

import json
from pathlib import Path

SLOW_MS = 500
SLICE_MS = 2_000
PEOPLE = {"patient": "patients", "doctor": "doctors", "admin": "the desk"}


class Incident:
    def __init__(self, name: str, data: dict) -> None:
        self.name = name
        self.data = data
        self.changes = {change["id"]: change for change in data["changes"]}
        self.programs = sorted({dot["program"] for dot in data["dots"] if "program" in dot})
        self.lines: dict[str, str] = {}
        for letter, texts in (("T", self._graph()), ("L", self._log()), ("A", self._alarm())):
            self.lines |= {f"{letter}{number}": text for number, text in enumerate(texts, 1)}

    @classmethod
    def load(cls, path: Path) -> "Incident":
        return cls(path.stem, json.loads(path.read_text(encoding="utf-8")))

    @property
    def suspects(self) -> list[str]:
        return [*self.changes, *self.programs]

    @property
    def times(self) -> str:
        return f"Version 2.1 went live at {_seconds(self.data['releasedAt'])}. The alarm rang at {_seconds(self.data['alarmAt'])}."

    def knows(self, source: str) -> bool:
        return source in self.lines or source in self.changes

    # --- what each reader gets ---

    def graph(self) -> str:
        return self._numbered("T")

    def log(self) -> str:
        seconds = self.data["alarm"]["seconds"]
        return f"The log:\n{self._numbered('L')}\n\nSaved with the alarm, about the last {seconds} seconds:\n{self._numbered('A')}"

    def release(self, ids: list[str] | None = None) -> str:
        return "\n\n".join(self._change(self.changes[key]) for key in ids or self.changes)

    def describe(self, suspects: list[str]) -> str:
        return "\n".join(
            f"- {name}: {'change in version 2.1, ' + self.changes[name]['title'] if name in self.changes else 'a program among the visitors'}"
            for name in suspects
        )

    # --- the lines ---

    def _numbered(self, letter: str) -> str:
        return "\n".join(f"{key}  {text}" for key, text in self.lines.items() if key[0] == letter)

    def _graph(self) -> list[str]:
        rows = []
        for start in range(0, self.data["alarmAt"], SLICE_MS):
            groups: dict[str, list[dict]] = {}
            for dot in self.data["dots"]:
                if start <= dot["from"] + dot["ms"] < start + SLICE_MS:
                    groups.setdefault(dot.get("program") or PEOPLE[dot["role"]], []).append(dot)
            texts = []
            for who, dots in sorted(groups.items()):
                slow = sum(dot["ms"] > SLOW_MS or not dot["ok"] for dot in dots)
                waits = sorted(dot["ms"] for dot in dots)
                texts.append(f"{who}: {len(dots)} pages, {slow} too slow, typical {waits[len(waits) // 2]} ms, longest {waits[-1]} ms")
            rows.append(f"{start / 1000:.0f}-{(start + SLICE_MS) / 1000:.0f} s  {'; '.join(texts) or 'no page finished'}")
        return rows

    def _log(self) -> list[str]:
        lines = [(self.data["releasedAt"], "version 2.1 is live")]
        for entry in self.data["log"]:
            about = entry.get("route") or entry.get("sql") or ""
            took = f" took {entry['ms']:.0f} ms" if "ms" in entry else ""
            work = f", {entry['queries']} database queries, {entry['queryMs']:.0f} ms of it in the database" if "queries" in entry else ""
            lines.append((entry["at"], f"{entry['msg']}{': ' if about else ''}{about}{took}{work}"))
        return [f"{_seconds(at)}  {text}" for at, text in sorted(lines)]

    def _alarm(self) -> list[str]:
        alarm = self.data["alarm"]
        lines = [alarm["text"]]
        lines += [
            f"page {page['route']}: opened {page['count']} times, {page['slow']} too slow, typical {page['typicalMs']} ms, "
            f"{page['queryShare'] * 100:.0f}% of its time in the database, {page['queriesEach']} queries each"
            for page in alarm["pages"]
        ]
        lines += [
            f"query {query['sql']}: ran {query['count']} times, typical {query['typicalMs']} ms, slowest {query['slowestMs']} ms, "
            f"{query['totalMs']} ms in total"
            for query in alarm["queries"]
        ]
        if alarm.get("plan"):
            lines.append(f"how the database runs the first of these queries: {alarm['plan']}")
        return lines

    @staticmethod
    def _change(change: dict) -> str:
        files = "\n".join(
            f"--- {part['file']}\n" + "\n".join(line["sign"] + line["text"] for line in part["lines"]) for part in change["diff"]
        )
        return f"{change['id']}: {change['title']}\n{change['message']}\n{files}"


def _seconds(ms: float) -> str:
    return f"{ms / 1000:.1f} s"
