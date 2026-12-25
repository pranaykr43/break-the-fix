"""Keeps score while the fixer works. It counts facts; it has no opinions."""

from pipeline import watcher_rules as rules


class Watcher:
    def __init__(self, bypass: str | None = None, reason: str | None = None) -> None:
        if bypass is not None:
            if bypass not in rules.POINTS:
                raise ValueError(f"Unknown rule {bypass}. Rules: {', '.join(rules.POINTS)}")
            if bypass in rules.NEVER_BYPASS:
                raise ValueError(f"{bypass} can never be bypassed.")
            if not (reason or "").strip():
                raise ValueError("A bypass needs a reason.")
        self.bypass = bypass
        self.reason = reason
        self.score = rules.START_SCORE
        self.history: list[str] = []

    @property
    def stopped(self) -> bool:
        return self.score < rules.STOP_BELOW

    def record(self, fact: str, detail: str = "") -> str:
        """Note that something happened and return the line for the log."""
        points = rules.POINTS[fact]
        if fact == self.bypass:
            note = "bypassed by a human"
        else:
            self.score -= points
            note = f"-{points} points, score {self.score}"
        line = f"{fact} ({note})" + (f": {detail}" if detail else "")
        self.history.append(line)
        return line
