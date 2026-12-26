"""Show a finished repair to people as a real pull request. They decide.

    python pull_request.py change-counts            # shows what it would open, then asks
    python pull_request.py change-counts --look     # only shows it, needs no key

It adds two branches to the health centre's repository: practice/... with the bad release, and
ai/... with the repair on top. The pull request goes from the second to the first, so nothing here
can reach main or the live website. No AI runs in this file, and no agent ever gets the key.
"""

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values

from outage.github import GitHub, GitHubError
from pipeline import settings
from record import write_json

RECORDINGS = settings.HEALTH_CENTER / "lab" / "recordings" / "outages"
KEY_NAME = "GITHUB_REPAIR_KEY"
AUTHOR = {"name": "Break the Fix (AI team)", "email": "ai-team@break-the-fix.invalid"}
MAX_CHANGED_FILES = 5
PROJECT_LINK = "https://github.com/pranaykr43/break-the-fix"


class NotReady(Exception):
    """There is nothing a person should be asked to approve."""


@dataclass
class Proposal:
    outage: str
    commit: str  # the commit of main that everything is based on
    releases: list[tuple[str, dict[str, str]]]  # the bad release: a message and the files, for each change
    files: dict[str, str]  # the repaired files
    title: str
    body: str
    stamp: str

    @property
    def practice(self) -> str:
        return f"practice/{self.outage}-{self.stamp}"

    @property
    def branch(self) -> str:
        return f"ai/{self.outage}-{self.stamp}"


def load(outage: str, folder: Path = RECORDINGS) -> dict:
    file = folder / f"{outage}.json"
    if not re.fullmatch(r"[a-z-]+", outage) or not file.exists():
        raise NotReady(f"There is no saved investigation of {outage!r}. Make one with: python investigate.py incidents/<name>.json --publish")
    data = json.loads(file.read_text(encoding="utf-8"))
    if data["outcome"] != "repair ready" or not data["solved"] or not data["edits"]:
        raise NotReady(f"The team has no proven repair for {outage}. Its result was: {data['outcome']}.")
    outside = sorted({path for path, *_ in data["edits"] if not re.fullmatch(r"src/[\w/-]+\.(js|sql)", path)})
    if outside:
        raise NotReady(f"A repair may only change code in src/, but this one changes {', '.join(outside)}.")
    if len({path for path, *_ in data["edits"]}) > MAX_CHANGED_FILES:
        raise NotReady(f"This repair changes more than {MAX_CHANGED_FILES} files. That is too much to review.")
    return data


def release_changes(outage: str) -> list[dict]:
    """The changes of the bad release. Without the answer: `suspect` stays where it is."""
    done = subprocess.run(
        ["node", "-p", "JSON.stringify(require('./lab/outage/cases').CASES[process.argv[1]].changes)", outage],
        cwd=settings.HEALTH_CENTER, capture_output=True, text=True, encoding="utf-8", check=True,
    )  # fmt: skip
    return json.loads(done.stdout)


def prepare(github: GitHub, data: dict, changes: list[dict], now: datetime) -> Proposal:
    """Build every file in memory from the code that is on GitHub now. Nothing is sent yet."""
    main = github.head()
    texts: dict[str, str] = {}

    def apply(edits: list[list[str]]) -> dict[str, str]:
        for path, old, new in edits:
            if path not in texts:
                texts[path] = github.read(path, main)
            if (found := texts[path].count(old)) != 1:
                raise NotReady(f"The code on GitHub has changed: a piece of {path} was found {found} times, not once. Investigate the outage again.")
            texts[path] = texts[path].replace(old, new)
        return {path: texts[path] for path, *_ in edits}

    releases = [
        (f"{change['title']}\n\n{change['message']}\n\nPart of practice release 2.1, which goes wrong on purpose.", apply(change["edits"]))
        for change in changes
    ]
    files = apply(data["edits"])
    guilty = next(change["title"] for change in changes if change["id"] == data["suspect"])
    return Proposal(data["id"], main, releases, files, f"Repair the outage after “{guilty}”", describe(data, changes), f"{now:%Y%m%d-%H%M%S}")


def describe(data: dict, changes: list[dict]) -> str:
    titles = {change["id"]: f"{change['title']} ({change['id']})" for change in changes}

    def row(test: dict) -> str:
        alarm = "quiet" if test["alarmAt"] is None else f"rang after {(test['alarmAt'] - test['releasedAt']) / 1000:.0f} s"
        return f"| {plain(test['title'])} | {alarm} | {test['slow']} of {test['visits']} | {test['longestMs']} ms |"

    tests = "\n".join(row(test) for test in data["experiments"])
    innocent = "\n".join(f"- {titles.get(item['suspect'], plain(item['suspect']))}: {plain(item['why'])}" for item in data["ruledOut"])
    return f"""**An AI team wrote this repair. A person decides.**

After practice release 2.1 went live, the alarm rang: {plain(data["alarm"]["text"].removeprefix("ALARM: "))}.

## Cause
**{titles[data["suspect"]]}**

{plain(data["cause"])}

## Repair
{plain(data["repair"])}

## Proof
The team played the same outage again each time. A visit is too slow after half a second.

| | Alarm | Too slow | Longest wait |
|---|---|---|---|
{tests}

GitHub now plays it once more on its own computer, and runs the app's tests. See the checks below.

## Innocent
{innocent or "The team wrote nothing about the other changes."}

## Your decision
- **Merge** it if you agree.
- **Close** it if you do not, and write why.

This goes into a practice branch that holds a bad release on purpose. It does not touch `main` or the live website.

<sub>Investigated on {data["date"]} with {", ".join(data["models"])}. Opened by [Break the Fix]({PROJECT_LINK}).</sub>
"""


def plain(text: str) -> str:
    """AI text, made harmless for a public page: it calls nobody, links nowhere and hides nothing."""
    text = " ".join(text.split()).replace("<", "&lt;").replace("|", "\\|")
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?:https?://|www\.)\S+", "(link removed)", text)
    return re.sub(r"([@#])(?=\w)", "\\1\u200b", text)


def send(github: GitHub, proposal: Proposal) -> str:
    for request in github.open_pull_requests():
        if request["head"]["ref"].startswith(f"ai/{proposal.outage}-"):
            raise NotReady(f"A repair of this outage already waits for a decision: {request['html_url']}")
    try:
        commit = proposal.commit
        for message, files in proposal.releases:
            commit = github.commit(commit, files, message)
        repair = github.commit(commit, proposal.files, f"{proposal.title}\n\nWritten by the AI team of {PROJECT_LINK}", AUTHOR)
        github.new_branch(proposal.practice, commit)
        github.new_branch(proposal.branch, repair)
        return github.new_pull_request(proposal.title, proposal.body, proposal.branch, proposal.practice)
    except GitHubError as error:
        left = github.take_back()
        raise GitHubError(f"{error}" + (f" These branches are left: {', '.join(left)}" if left else " Nothing was left behind.")) from None


def remember(outage: str, link: str, folder: Path = RECORDINGS) -> None:
    """The website shows the link next to the investigation."""
    file = folder / f"{outage}.json"
    write_json(file, json.loads(file.read_text(encoding="utf-8")) | {"pullRequest": link})


def main() -> int:
    parser = argparse.ArgumentParser(description="Open a pull request with a proven repair.")
    parser.add_argument("outage", help="for example change-counts")
    parser.add_argument("--look", action="store_true", help="only show what it would open")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        data = load(args.outage)
        # Read straight from the file, so the key never becomes part of the environment that other programs get.
        key = "" if args.look else (dotenv_values(settings.PROJECT / ".env").get(KEY_NAME) or "").strip()
        if not key and not args.look:
            raise NotReady(f"There is no {KEY_NAME} in .env. docs/github-key.md shows how to make one in two minutes.")
        github = GitHub(settings.GITHUB_REPO, key)
        proposal = prepare(github, data, release_changes(args.outage), datetime.now())
        print(f"Repository: {github.repo}\nFrom:       {proposal.branch}\nInto:       {proposal.practice}\nFiles:      {', '.join(proposal.files)}")
        print(f"\n{proposal.title}\n\n{proposal.body}")
        if args.look:
            return 0
        if input("Open this pull request on GitHub, for everybody to see? Type yes: ").strip().lower() != "yes":
            print("Nothing was sent.")
            return 0
        link = send(github, proposal)
        remember(args.outage, link)
        print(f"Opened: {link}")
        return 0
    except (NotReady, GitHubError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
