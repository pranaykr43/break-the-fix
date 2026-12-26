"""Plays the outage again, with something left out or repaired. This is how code checks a theory.

The health centre does the work: it opens a private clinic with invented people, puts the release
live and measures every visit. The clinic runs under Node's permission model and sees no keys.
"""

import difflib
import json
import subprocess
from pathlib import Path

from pipeline import settings

TIMEOUT_SECONDS = 150


def replay(case: str, *, without: str | None = None, edits: list[list[str]] | None = None, history: int | None = None) -> dict:
    return _play({"case": case, "without": without, "edits": edits or [], "history": history})


def record(case: str) -> dict:
    """A fresh outage with everything a reader needs to know about it."""
    return _play({"record": case})


def _play(wanted: dict) -> dict:
    try:
        done = subprocess.run(
            ["node", "lab/outage/play.js"], cwd=settings.HEALTH_CENTER, input=json.dumps(wanted),
            capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_SECONDS,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return {"error": f"the clinic gave no answer within {TIMEOUT_SECONDS} seconds"}
    if done.returncode != 0:
        return {"error": done.stderr.strip()[-600:] or "the clinic stopped"}
    return json.loads(done.stdout)


def edits_between(before: Path, after: Path, names: list[str]) -> list[list[str]]:
    """The changes as (file, old text, new text). Each old text appears exactly once in its file."""
    edits = []
    for name in names:
        old, new = ((folder / name).read_text(encoding="utf-8") for folder in (before, after))
        edits += [[name, *pair] for pair in _small_edits(old, new) or [(old, new)]]
    return edits


def _small_edits(old: str, new: str) -> list[tuple[str, str]] | None:
    a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
    for context in (0, 1, 3, 8):
        pairs = [
            ("".join(a[group[0][1] : group[-1][2]]), "".join(b[group[0][3] : group[-1][4]]))
            for group in difflib.SequenceMatcher(None, a, b, autojunk=False).get_grouped_opcodes(context)
        ]
        text = old
        for before, after in pairs:
            if not before or text.count(before) != 1:
                break
            text = text.replace(before, after)
        else:
            if text == new:
                return pairs
    return None
