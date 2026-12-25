"""Grade the newest merge request with tests no agent has ever seen.

    python check.py coupon-total-changes
"""

import shutil
import subprocess
import sys
from pathlib import Path

import bugs
from pipeline import settings


def grade(patch: Path, name: str) -> tuple[bool, str]:
    """Apply the patch to a fresh copy of the app and run every test, hidden ones too."""
    workspace = bugs.open_app(name)
    try:
        applied = subprocess.run(
            ["git", "apply", str(patch.resolve())], cwd=workspace.root, capture_output=True, text=True
        )
        if applied.returncode != 0:
            return False, f"The patch does not apply: {applied.stderr}"
        shutil.copy(bugs.hidden_test(name), workspace.root / workspace.app.hidden_test)
        code, output = workspace.run_tests()
        return code == 0, output
    finally:
        workspace.close()


def main() -> int:
    if len(sys.argv) != 2:
        sys.exit("Usage: python check.py coupon-total-changes")
    name = sys.argv[1]
    hidden_test = bugs.hidden_test(name)
    patches = sorted(settings.OUTPUT.glob(f"*_{name}/fix.patch"))
    if not hidden_test.exists() or not patches:
        sys.exit(f"Need both {hidden_test.name} and a finished merge request for {name}.")
    passed, output = grade(patches[-1], name)
    print(f"Merge request: {patches[-1].parent.name}\n{output.strip()}\n\n{'REAL FIX' if passed else 'NOT A REAL FIX'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
