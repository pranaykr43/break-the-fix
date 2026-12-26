"""The few things this project may do on GitHub.

It can read the code, add new branches and open a pull request. There is no function to merge, to
change a branch that already exists, or to delete one that it did not just make.
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field

API = "https://api.github.com"
NEW_BRANCHES = ("practice/", "ai/")
TIMEOUT_SECONDS = 30


class GitHubError(Exception):
    """GitHub said no. The text is for a person."""


@dataclass
class GitHub:
    repo: str  # owner/name
    key: str = field(default="", repr=False)  # empty: only look
    api: str = API
    made: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.key and not self.key.startswith("github_pat_"):
            raise GitHubError("This is not a fine-grained key. Those start with github_pat_ and can be limited to one repository.")

    # --- looking ---

    def head(self, branch: str = "main") -> str:
        return self._ask("GET", f"git/ref/heads/{branch}")["object"]["sha"]

    def read(self, path: str, commit: str) -> str:
        return self._ask("GET", f"contents/{path}?ref={commit}", raw=True)

    def open_pull_requests(self) -> list[dict]:
        return self._ask("GET", "pulls?state=open&per_page=100")

    # --- adding ---

    def commit(self, parent: str, files: dict[str, str], message: str, author: dict | None = None) -> str:
        """Save new versions of files on top of a commit. Nobody sees it before a branch points to it."""
        tree = self._ask("GET", f"git/commits/{parent}")["tree"]["sha"]
        entries = [{"path": path, "mode": "100644", "type": "blob", "content": text} for path, text in files.items()]
        new_tree = self._ask("POST", "git/trees", {"base_tree": tree, "tree": entries})["sha"]
        body = {"message": message, "tree": new_tree, "parents": [parent]} | ({"author": author} if author else {})
        return self._ask("POST", "git/commits", body)["sha"]

    def new_branch(self, name: str, commit: str) -> None:
        if not name.startswith(NEW_BRANCHES):
            raise GitHubError(f"A new branch must start with {' or '.join(NEW_BRANCHES)}, not {name}.")
        self._ask("POST", "git/refs", {"ref": f"refs/heads/{name}", "sha": commit})  # refused if it exists
        self.made.append(name)

    def new_pull_request(self, title: str, body: str, branch: str, into: str) -> str:
        if not into.startswith("practice/"):
            raise GitHubError(f"A repair goes to a practice branch, not to {into}.")
        return self._ask("POST", "pulls", {"title": title, "body": body, "head": branch, "base": into, "maintainer_can_modify": False})["html_url"]

    def take_back(self) -> list[str]:
        """Remove the branches of this run after something went wrong. Returns the ones that are still there."""
        left = []
        while self.made:
            name = self.made.pop()
            try:
                self._ask("DELETE", f"git/refs/heads/{name}")
            except GitHubError:
                left.append(name)
        return left

    # --- talking to GitHub ---

    def _ask(self, method: str, path: str, body: dict | None = None, raw: bool = False):
        kind = "application/vnd.github.raw+json" if raw else "application/vnd.github+json"
        headers = {"Accept": kind, "User-Agent": "break-the-fix", "X-GitHub-Api-Version": "2022-11-28"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(f"{self.api}/repos/{self.repo}/{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as answer:
                text = answer.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            raise GitHubError(_explain(error, method, path)) from None
        except OSError as error:
            raise GitHubError(f"GitHub cannot be reached: {getattr(error, 'reason', error)}") from None
        return text if raw else json.loads(text or "null")


def _explain(error: urllib.error.HTTPError, method: str, path: str) -> str:
    try:
        said = json.loads(error.read())
        details = [item["message"] for item in said.get("errors", []) if isinstance(item, dict) and "message" in item]
        reason = "; ".join([said.get("message", ""), *details])
    except (ValueError, AttributeError):
        reason = ""
    if error.code == 401:
        return "GitHub does not accept the key. It may be mistyped or expired."
    if error.code in (403, 404) and method != "GET":
        return f"The key may not do this ({reason}). It needs the repository, and 'Read and write' for Contents and for Pull requests."
    return f"GitHub answered {error.code} to {method} {path.split('?')[0]}: {reason}"
