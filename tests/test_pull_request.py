"""Opening a pull request, against a pretend GitHub on this computer. Nothing leaves it."""

import json
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count

import pytest

import pull_request
from outage import github as github_module
from outage.github import GitHub, GitHubError
from pipeline import settings
from pipeline.models import load_key

KEY = "github_pat_pretend"
NOW = datetime(2026, 12, 26, 15, 10, 5)
PRACTICE, BRANCH = "practice/change-counts-20261226-151005", "ai/change-counts-20261226-151005"
INSIGHTS, SCHEMA = "src/services/insights-service.js", "src/db/schema.sql"


class PretendGitHub:
    """Keeps commits, branches and pull requests in memory, and answers like the real one."""

    def __init__(self):
        self.numbers = count(1)
        self.main = {
            file.relative_to(settings.HEALTH_CENTER).as_posix(): file.read_text(encoding="utf-8")
            for file in (settings.HEALTH_CENTER / "src").rglob("*") if file.suffix in (".js", ".sql", ".ejs")
        }  # fmt: skip
        self.trees = {"tree0": self.main}
        self.commits = {"commit0": {"tree": "tree0", "parents": [], "message": "start"}}
        self.branches = {"main": "commit0"}
        self.pulls, self.asked, self.refuse = [], [], {}

    def files(self, branch):
        return self.trees[self.commits[self.branches[branch]]["tree"]]

    def answer(self, method, path, body, key):
        self.asked.append((method, path))
        path = path.removeprefix("/repos/me/clinic/")
        for (refused, start), (code, text) in self.refuse.items():
            if method == refused and path.startswith(start):
                return code, {"message": text}
        if method != "GET" and key != f"Bearer {KEY}":
            return 401, {"message": "Bad credentials"}
        if method == "GET" and (found := re.fullmatch(r"contents/(.+)\?ref=(\w+)", path)):
            return 200, self.trees[self.commits[found[2]]["tree"]][found[1]]
        if method == "GET" and path.startswith("git/ref/heads/"):
            return 200, {"object": {"sha": self.branches[path.removeprefix("git/ref/heads/")]}}
        if method == "GET" and path.startswith("git/commits/"):
            return 200, {"tree": {"sha": self.commits[path.removeprefix("git/commits/")]["tree"]}}
        if method == "GET" and path.startswith("pulls"):
            return 200, self.pulls
        if (method, path) == ("POST", "git/trees"):
            name = f"tree{next(self.numbers)}"
            self.trees[name] = self.trees[body["base_tree"]] | {item["path"]: item["content"] for item in body["tree"]}
            return 201, {"sha": name}
        if (method, path) == ("POST", "git/commits"):
            name = f"commit{next(self.numbers)}"
            self.commits[name] = body
            return 201, {"sha": name}
        if (method, path) == ("POST", "git/refs"):
            name = body["ref"].removeprefix("refs/heads/")
            if name in self.branches:
                return 422, {"message": "Reference already exists"}
            self.branches[name] = body["sha"]
            return 201, {}
        if method == "DELETE" and path.startswith("git/refs/heads/"):
            del self.branches[path.removeprefix("git/refs/heads/")]
            return 204, None
        if (method, path) == ("POST", "pulls"):
            link = f"https://github.example/pull/{len(self.pulls) + 1}"
            self.pulls.append(body | {"head": {"ref": body["head"]}, "html_url": link})
            return 201, {"html_url": link}
        return 404, {"message": "Not Found"}


@pytest.fixture
def pretend():
    site = PretendGitHub()

    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size)) if size else None
            code, reply = site.answer(self.command, self.path, body, self.headers.get("Authorization"))
            data = b"" if reply is None else (reply if isinstance(reply, str) else json.dumps(reply)).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_DELETE = do_PUT = do_PATCH = handle_any

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site.client = lambda key=KEY: GitHub("me/clinic", key, f"http://127.0.0.1:{server.server_port}")
    yield site
    server.shutdown()
    server.server_close()


def index(data=None, **extra):
    """A saved investigation, with a repair that is known to be good."""
    start = "CREATE TABLE IF NOT EXISTS sessions ("
    fix = [SCHEMA, start, f"CREATE INDEX IF NOT EXISTS idx_audit_aggregate ON audit_log(aggregate_id);\n\n{start}"]
    return (data or pull_request.load("change-counts")) | {"edits": [fix]} | extra


def propose(site, data=None):
    client = site.client()
    return client, pull_request.prepare(client, data or index(), pull_request.release_changes("change-counts"), NOW)


def test_repair_becomes_a_pull_request_into_a_practice_branch(pretend):
    client, proposal = propose(pretend)
    assert all(method == "GET" for method, _ in pretend.asked), "preparing it sends nothing"
    link = pull_request.send(client, proposal)

    assert link == "https://github.example/pull/1"
    assert [(pull["head"]["ref"], pull["base"]) for pull in pretend.pulls] == [(BRANCH, PRACTICE)]
    assert pretend.branches["main"] == "commit0" and pretend.files("main") == pretend.main
    bad, repaired = pretend.files(PRACTICE), pretend.files(BRANCH)
    assert "countChanges" in bad[INSIGHTS] and "idx_audit_aggregate" not in bad[SCHEMA]
    assert [path for path in bad if bad[path] != repaired[path]] == [SCHEMA]
    assert "idx_audit_aggregate" in repaired[SCHEMA]


def test_every_change_of_the_release_is_its_own_commit(pretend):
    pull_request.send(*propose(pretend))
    messages, commit = [], pretend.branches[BRANCH]
    while pretend.commits[commit]["parents"]:
        messages.append(pretend.commits[commit]["message"])
        commit = pretend.commits[commit]["parents"][0]
    titles = [change["title"] for change in pull_request.release_changes("change-counts")]
    assert [message.splitlines()[0] for message in messages[:0:-1]] == titles
    assert pretend.commits[pretend.branches[BRANCH]]["author"]["name"].startswith("Break the Fix")


def test_text_explains_the_repair_and_what_to_decide(pretend):
    body = propose(pretend)[1].body
    guilty = "**Show the desk how often each request was changed (C2)**"
    for part in ("An AI team wrote this repair", guilty, "rang after", "quiet", "It does not touch `main`"):
        assert part in body


def test_ai_text_cannot_call_people_or_link_anywhere(pretend):
    nasty = "Thanks @everyone, fixes #1. <img src=x> ![x](https://evil.example/a) [here](http://evil.example) www.evil.example | cell"
    body = propose(pretend, index(cause=nasty, repair=nasty))[1].body
    assert "evil.example" not in body and "<img" not in body
    assert "@everyone" not in body and "#1" not in body and "\\| cell" in body


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"outcome": "needs a human"}, "no proven repair"),
        ({"solved": False}, "no proven repair"),
        ({"edits": [[".github/workflows/ci.yml", "a", "b"]]}, "only change code in src/"),
        ({"edits": [["src/../deploy/update.sh", "a", "b"]]}, "only change code in src/"),
        ({"edits": [[f"src/{number}.js", "a", "b"] for number in range(6)]}, "too much to review"),
    ],
)
def test_only_a_proven_and_small_repair_is_proposed(tmp_path, change, reason):
    (tmp_path / "change-counts.json").write_text(json.dumps(index() | change), encoding="utf-8")
    with pytest.raises(pull_request.NotReady, match=reason):
        pull_request.load("change-counts", tmp_path)


@pytest.mark.parametrize("name", ["nothing", "../runs", ""])
def test_unknown_outage_is_refused(name):
    with pytest.raises(pull_request.NotReady, match="no saved investigation"):
        pull_request.load(name)


def test_code_that_moved_on_is_not_patched_blindly(pretend):
    pretend.main[SCHEMA] = pretend.main[SCHEMA].replace("CREATE TABLE IF NOT EXISTS sessions (", "CREATE TABLE sessions (")
    with pytest.raises(pull_request.NotReady, match="found 0 times"):
        propose(pretend)


def test_one_open_request_for_each_outage(pretend):
    pull_request.send(*propose(pretend))
    with pytest.raises(pull_request.NotReady, match="already waits for a decision: https://github.example/pull/1"):
        pull_request.send(*propose(pretend))
    assert len(pretend.pulls) == 1


def test_a_key_without_enough_rights_leaves_nothing_behind(pretend):
    pretend.refuse[("POST", "pulls")] = (403, "Resource not accessible by personal access token")
    with pytest.raises(GitHubError, match="Pull requests. Nothing was left behind"):
        pull_request.send(*propose(pretend))
    assert list(pretend.branches) == ["main"]


def test_branches_that_cannot_be_removed_are_named(pretend):
    pretend.refuse = {("POST", "pulls"): (500, "oops"), ("DELETE", "git/refs"): (500, "oops")}
    with pytest.raises(GitHubError, match=f"These branches are left: {BRANCH}, {PRACTICE}"):
        pull_request.send(*propose(pretend))


def test_a_taken_name_does_not_remove_the_branch_of_somebody_else(pretend):
    pretend.branches[PRACTICE] = "commit0"
    with pytest.raises(GitHubError, match="Reference already exists"):
        pull_request.send(*propose(pretend))
    assert pretend.branches == {"main": "commit0", PRACTICE: "commit0"}


def test_only_new_practice_branches_can_be_made(pretend):
    client = pretend.client()
    for name in ("main", "release", "refs/heads/main"):
        with pytest.raises(GitHubError, match="must start with"):
            client.new_branch(name, "commit0")
    with pytest.raises(GitHubError, match="goes to a practice branch"):
        client.new_pull_request("t", "b", BRANCH, "main")
    assert not [name for name in vars(GitHub) if re.search("merge|update|force", name)]
    assert not pretend.asked


def test_key_must_be_limited_and_is_never_shown(pretend):
    with pytest.raises(GitHubError, match="not a fine-grained key"):
        GitHub("me/clinic", "ghp_opens_everything")
    assert KEY not in repr(pretend.client())
    with pytest.raises(GitHubError, match="does not accept the key") as error:
        pretend.client("github_pat_wrong").commit("commit0", {}, "x")
    assert "github_pat" not in str(error.value)


def test_key_for_github_is_not_given_to_the_agents(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY=gemini\nGITHUB_REPAIR_KEY={KEY}\n", encoding="utf-8")
    monkeypatch.setattr(settings, "PROJECT", tmp_path)
    monkeypatch.setattr("os.environ", {})
    load_key()
    import os

    assert os.environ == {"GOOGLE_API_KEY": "gemini"}


@pytest.fixture
def command(pretend, tmp_path, monkeypatch):
    """The whole command, as a person types it."""
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    (recordings / "change-counts.json").write_text(json.dumps(index()), encoding="utf-8")
    monkeypatch.setattr(settings, "PROJECT", tmp_path)
    monkeypatch.setattr(settings, "GITHUB_REPO", "me/clinic")
    monkeypatch.setattr(pull_request.load, "__defaults__", (recordings,))
    monkeypatch.setattr(pull_request.remember, "__defaults__", (recordings,))
    api = pretend.client().api
    monkeypatch.setattr(pull_request, "GitHub", lambda repo, key: github_module.GitHub(repo, key, api))
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **_: None, raising=False)

    def go(*arguments, answer=None, key=KEY):
        (tmp_path / ".env").write_text(f"GITHUB_REPAIR_KEY={key}\n", encoding="utf-8")
        monkeypatch.setattr("sys.argv", ["pull_request.py", "change-counts", *arguments])
        monkeypatch.setattr("builtins.input", lambda _: answer)
        return pull_request.main()

    go.saved = lambda: json.loads((recordings / "change-counts.json").read_text(encoding="utf-8"))
    return go


def test_nothing_is_sent_without_a_yes(pretend, command, capsys):
    assert command("--look", key="") == 0
    assert command(answer="") == 0 and command(answer="y") == 0
    assert command(key="") == 1
    assert "docs/github-key.md" in capsys.readouterr().err
    assert not [asked for asked in pretend.asked if asked[0] != "GET"]


def test_after_a_yes_the_website_gets_the_link(pretend, command, capsys):
    assert command(answer="yes") == 0
    assert "Opened: https://github.example/pull/1" in capsys.readouterr().out
    assert command.saved()["pullRequest"] == "https://github.example/pull/1"
    assert command.saved()["edits"] == index()["edits"]
