"""The apps the team can repair, and how to run each one safely.

Everything that depends on the language is here. To add an app, describe it once and the
rest of the pipeline stays the same.
"""

import ast
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pipeline import settings

SKIP = ("__pycache__", ".pytest_cache", "node_modules")


class NotAllowed(Exception):
    """An agent asked for something it is not permitted to do."""


@dataclass(frozen=True)
class App:
    name: str
    folder: Path
    source: str  # the only folder the fixer may change
    code_types: tuple[str, ...]
    rules: str
    tests: str
    repro_test: str
    attack_test: str
    hidden_test: str
    scenarios: Path
    ticket_prefix: str
    test_guide: str

    def create(self, folder: Path) -> None:
        """Put a fresh copy of the app in a folder that does not exist yet."""
        copy_app(self.folder, folder)

    def check_test_code(self, code: str) -> None:
        raise NotImplementedError

    def check_fix(self, path: str, text: str) -> None:
        """Refuse new source code that reaches outside the app."""

    def run_tests(self, root: Path, targets: tuple[str, ...]) -> tuple[int, str]:
        """Exit code 0 = passed, 1 = a test failed, anything else = tests did not run properly."""
        raise NotImplementedError

    def run_script(self, root: Path, script: str) -> tuple[int, str]:
        raise NotImplementedError


def copy_app(source: Path, destination: Path) -> None:
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(*SKIP))
    if (source / "node_modules").exists():
        link_folder((source / "node_modules").resolve(), destination / "node_modules")


def link_folder(target: Path, link: Path) -> None:
    """Point to a big folder instead of copying it."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def run(command: list[str], root: Path, **extra: str) -> tuple[int, str]:
    # The code is partly written by an AI, so it never gets to see your API keys.
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET"))}
    try:
        done = subprocess.run(
            command,
            cwd=root,
            env=env | extra,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=settings.TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return -1, f"It did not finish within {settings.TEST_TIMEOUT_SECONDS} seconds."
    return done.returncode, done.stdout + done.stderr


# --- Python shops ---

PYTHON_IMPORTS = {"pytest", "shop", "copy", "dataclasses", "datetime"}
PYTHON_FORBIDDEN = {"open", "exec", "eval", "compile", "input", "breakpoint", "globals", "vars", "getattr"}


class PythonApp(App):
    def check_test_code(self, code: str) -> None:
        """Refuse AI-written tests that do more than test the shop.

        This is a basic filter, not a sandbox. Docker is still needed for real use.
        """
        try:
            tree = ast.parse(code)
        except SyntaxError as error:
            raise NotAllowed(f"The test is not valid Python: {error}") from error
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or "."]
            for module in modules:
                if module.split(".")[0] not in PYTHON_IMPORTS:
                    raise NotAllowed(f"Tests may not import {module}.")
            if isinstance(node, ast.Name) and (node.id in PYTHON_FORBIDDEN or node.id.startswith("__")):
                raise NotAllowed(f"Tests may not use {node.id}.")
            if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
                raise NotAllowed(f"Tests may not use {node.attr}.")

    def run_tests(self, root: Path, targets: tuple[str, ...]) -> tuple[int, str]:
        options = ("-q", "--tb=short", "-p", "no:cacheprovider", f"--rootdir={root}")
        code, output = self._python(root, "-m", "pytest", *options, *(targets or (self.tests,)))
        return code, output[-4000:]

    def run_script(self, root: Path, script: str) -> tuple[int, str]:
        return self._python(root, "-c", script)

    @staticmethod
    def _python(root: Path, *arguments: str) -> tuple[int, str]:
        # The shop needs no pytest plugins, and this starts faster.
        extra = {"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
        return run([sys.executable, *arguments], root, **extra)


def python_shop(folder: Path) -> PythonApp:
    return PythonApp(
        name=folder.name,
        folder=folder,
        source="shop",
        code_types=(".py",),
        rules="docs/business_rules.md",
        tests="tests",
        repro_test="tests/test_reproduction.py",
        attack_test="tests/test_attack.py",
        hidden_test="tests/test_hidden.py",
        scenarios=settings.SCENARIOS / f"{folder.name}.py",
        ticket_prefix="SHOP",
        test_guide="Tests are one complete pytest file. Import only pytest, shop and datetime.",
    )


# --- the health center (JavaScript) ---

NODE_TEST_FILES = {"node:test", "node:assert", "node:assert/strict", "../lab/clinic"}
NODE_FORBIDDEN = re.compile(
    r"\b(?:process|global)\s*[.\[]|\b(?:eval|Function|fetch|import)\s*\(|[.'\"`]constructor\b"
    r"|\b(?:child_process|globalThis|WebSocket|__proto__)\b"
    # SQLite can open and write files by itself, and Node's permission model does not see that.
    r"|(?i:\b(?:attach|detach|vacuum|load_extension|loadextension)\b)|\.(?:backup|serialize)\s*\("
)
REQUIRE = re.compile(r"\brequire\b(?:\(\s*['\"]([^'\"]+)['\"]\s*\))?")
DID_NOT_RUN = re.compile(r"SyntaxError|ReferenceError|Cannot find module|ERR_ACCESS_DENIED|ERR_UNKNOWN_BUILTIN")
NOISE = re.compile(r"^\s*(?:duration_ms|type:|\.\.\.|---|# (?:suites|cancelled|skipped|todo|duration_ms)|\(node:|\(Use `node).*$\n?", re.M)


@dataclass(frozen=True)
class HealthCenter(App):
    broken_by: str = field(default="healthy")

    def create(self, folder: Path) -> None:
        """The health center makes its own practice copy, so both projects always agree on it."""
        script = "const {createPracticeCopy}=require('./lab/practice-copy');const b=require('./lab/breaks');" \
            "createPracticeCopy(process.argv[1],b.find((x)=>x.id===process.argv[2])||{})"  # fmt: skip
        done = subprocess.run(
            ["node", "-e", script, str(folder), self.broken_by], cwd=self.folder, capture_output=True, text=True
        )
        if done.returncode != 0:
            raise RuntimeError(f"Could not copy the health center: {done.stderr[-600:]}")
        (folder / "lab" / "checks.js").unlink()  # the watchdog's checks are not for the agents
        (folder / "docs").mkdir()
        (folder / "test").mkdir()
        shutil.copy(self.folder / "docs" / "business-rules.md", folder / self.rules)
        shutil.copy(settings.PROJECT / "health_center" / "visible.test.js", folder / "test" / "visits.test.js")

    def check_test_code(self, code: str) -> None:
        for name in REQUIRE.findall(code):
            if name not in NODE_TEST_FILES and not re.fullmatch(r"\.\./src/[\w/-]+(?:\.js)?", name):
                raise NotAllowed(f"Tests may not require {name or 'anything that is not a plain file name'}.")
        self._check_words(code)

    def check_fix(self, path: str, text: str) -> None:
        for name in REQUIRE.findall(text):
            inside = name.startswith(".") and posixpath.normpath(posixpath.join(posixpath.dirname(path), name)).startswith("src/")
            if name != "node:crypto" and not inside:
                raise NotAllowed(f"The fix may not require {name or 'anything that is not a plain file name'}.")
        self._check_words(text)

    @staticmethod
    def _check_words(code: str) -> None:
        if found := NODE_FORBIDDEN.search(code):
            raise NotAllowed(f"Not allowed here: {found.group().strip()}")

    def run_tests(self, root: Path, targets: tuple[str, ...]) -> tuple[int, str]:
        files = targets or tuple(sorted(f"test/{p.name}" for p in (root / "test").glob("*.test.js")))
        worst, outputs = 0, []
        for file in files:
            code, output = self._node(root, "--test-reporter=tap", file)
            if code in (0, 1) and self._did_not_run(output, file):
                code = 2
            worst = code if code not in (0, 1) else max(worst, code) if worst in (0, 1) else worst
            outputs.append(NOISE.sub("", output))
        return worst, "\n".join(outputs)[-4000:]

    @staticmethod
    def _did_not_run(output: str, file: str) -> bool:
        """A broken test is not proof of a broken app."""
        names = re.findall(r"^\s*# Subtest: (.+)$", output, re.M)
        if DID_NOT_RUN.search(output) or all(Path(name).name == Path(file).name for name in names):
            return True
        # "x is not a function" thrown by the test itself is a mistake in the test.
        mistake = re.search(r"TypeError.*?stack: \|-\s*\n\s*([^\n]+)", output, re.S)
        return bool(mistake) and Path(file).name in mistake.group(1)

    def run_script(self, root: Path, script: str, *arguments: str) -> tuple[int, str]:
        code, output = self._node(root, "-e", script, *arguments)
        return code, output if code else next((line for line in output.splitlines() if line.startswith("{")), "")

    @staticmethod
    def _node(root: Path, *arguments: str) -> tuple[int, str]:
        """Node may read only this copy and its packages. It cannot write files or start programs."""
        read = [f"--allow-fs-read={folder}" for folder in (root, (root / "node_modules").resolve())]
        return run(["node", "--no-warnings", "--permission", "--allow-addons", *read, *arguments], root)


def health_center(broken_by: str = "healthy") -> HealthCenter:
    return HealthCenter(
        name="health_center",
        folder=settings.HEALTH_CENTER,
        source="src",
        code_types=(".js", ".sql"),
        rules="docs/business-rules.md",
        tests="test",
        repro_test="test/reproduction.test.js",
        attack_test="test/attack.test.js",
        hidden_test="test/hidden.test.js",
        scenarios=settings.SCENARIOS / "health_center.js",
        ticket_prefix="CLINIC",
        test_guide=(settings.PROJECT / "health_center" / "test_guide.md").read_text(encoding="utf-8"),
        broken_by=broken_by,
    )


def health_center_breaks() -> list[dict]:
    done = subprocess.run(
        ["node", "-p", "JSON.stringify(require('./lab/breaks'))"],
        cwd=settings.HEALTH_CENTER, capture_output=True, text=True, encoding="utf-8", check=True,
    )  # fmt: skip
    return json.loads(done.stdout)
