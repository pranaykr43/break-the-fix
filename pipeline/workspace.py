"""A private copy of the app, and safe ways to read, change and test it."""

import difflib
import json
import os
import tempfile
from pathlib import Path

from pipeline import settings
from pipeline.apps import SKIP, App, NotAllowed, copy_app, python_shop


class Workspace:
    def __init__(self, app: App | None = None, planted_bug: list[tuple[str, str, str]] = ()) -> None:
        """Copy the app twice: `original` stays as the customer met it, `root` is for the agents.

        A planted bug is a list of (file, old text, new text), used for practice complaints.
        """
        self.app = app or python_shop(settings.APP)
        self._folder = tempfile.TemporaryDirectory(prefix="bug-pipeline-", ignore_cleanup_errors=True)
        folder = Path(self._folder.name).resolve()
        self.original = folder / "original"
        self.root = folder / "app"
        self.app.create(self.original)
        for path, old, new in planted_bug:
            self._replace_once(self.original / path, old, new)
        copy_app(self.original, self.root)

    def close(self) -> None:
        self._folder.cleanup()

    # --- reading and changing files ---

    def _resolve(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise NotAllowed(f"{path} is outside the app.")
        return full

    @staticmethod
    def _files(folder: Path, types: tuple[str, ...]) -> list[str]:
        found = []
        for parent, folders, names in os.walk(folder):
            folders[:] = [name for name in folders if name not in SKIP]
            found += [(Path(parent) / name).relative_to(folder).as_posix() for name in names if name.endswith(types)]
        return sorted(found)

    def files(self) -> list[str]:
        return self._files(self.root, (*self.app.code_types, ".md"))

    def read(self, path: str) -> str:
        full = self._resolve(path)
        if not full.is_file():
            raise NotAllowed(f"{path} does not exist. Files: {', '.join(self.files())}")
        return full.read_text(encoding="utf-8")

    def write(self, path: str, text: str) -> None:
        self._resolve(path).write_text(text, encoding="utf-8", newline="\n")

    def replace_in_source(self, path: str, old: str, new: str) -> None:
        """Change one piece of the app's own code. Tests and docs are off limits."""
        full = self._resolve(path)
        source, types = self.app.source, self.app.code_types
        if full.relative_to(self.root).parts[0] != source or full.suffix not in types:
            raise NotAllowed(f"You may only change {' and '.join(types)} files in {source}/, not {path}.")
        self.read(path)  # a missing file gives a helpful message
        self.app.check_fix(full.relative_to(self.root).as_posix(), new)
        self._replace_once(full, old, new)

    @classmethod
    def _replace_once(cls, file: Path, old: str, new: str) -> None:
        text = cls._text(file)
        found = text.count(old) if old else 0
        if found != 1:
            raise ValueError(f"old_text must appear exactly once in {file.name}, but it appears {found} times.")
        file.write_text(text.replace(old, new), encoding="utf-8", newline="\n")

    # --- comparing with the original app ---

    def changed_files(self) -> list[str]:
        """Source files that differ from the original app."""
        before, after = (set(self._files(folder, self.app.code_types)) for folder in (self.original, self.root))
        after -= {self.app.repro_test, self.app.attack_test}
        return sorted(
            name
            for name in before | after
            if name not in before or name not in after or self._text(self.original / name) != self._text(self.root / name)
        )

    def diff(self) -> str:
        chunks = []
        for name in self.changed_files():
            sides = [
                self._text(folder / name).splitlines(keepends=True) if (folder / name).exists() else []
                for folder in (self.original, self.root)
            ]
            chunks.extend(difflib.unified_diff(*sides, fromfile=f"a/{name}", tofile=f"b/{name}"))
        return "".join(chunks)

    @staticmethod
    def _text(path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def behaviour_changes(self, show: int = 10) -> str:
        """Run the same simple situations on the original and the current app, and list every difference."""
        script = self.app.scenarios.read_text(encoding="utf-8")
        results = []
        for root in (self.original, self.root):
            code, output = self.app.run_script(root, script)
            if code != 0:
                return f"The comparison could not run:\n{output}"
            results.append(json.loads(output))
        before, after = results
        changes = [
            f"- {name}: before {before.get(name, 'missing')}, now {after.get(name, 'missing')}"
            for name in before | after
            if before.get(name) != after.get(name)
        ]
        if not changes:
            return f"None in {len(before)} simple situations."
        more = f"\n- and {len(changes) - show} more" if len(changes) > show else ""
        return f"{len(changes)} of {len(before)} simple situations changed:\n" + "\n".join(changes[:show]) + more

    # --- running tests ---

    def run_tests(self, *targets: str) -> tuple[int, str]:
        """Exit code 0 = passed, 1 = a test failed, anything else = tests did not run properly."""
        return self.app.run_tests(self.root, targets)

    def try_test(self, code: str, on_original: bool = False) -> tuple[int, str]:
        """Run one extra test on a throwaway copy, so nothing in the workspace changes."""
        self.app.check_test_code(code)
        with tempfile.TemporaryDirectory(prefix="bug-pipeline-try-", ignore_cleanup_errors=True) as folder:
            copy = Path(folder).resolve() / "app"
            copy_app(self.original if on_original else self.root, copy)
            (copy / self.app.attack_test).write_text(code, encoding="utf-8")
            return self.app.run_tests(copy, (self.app.attack_test,))
