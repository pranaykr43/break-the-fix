"""The harder bugs. Each file here holds one bug: how it is planted, its ticket, and fixes for the exam.

SPOILERS: these files contain the answers. Agents never see them, because they only get a
private copy of the shop. To try solving a bug yourself, read only its complaint in feedback/.
"""

from importlib import import_module
from pathlib import Path

from pipeline import settings
from pipeline.apps import health_center, python_shop
from pipeline.workspace import Workspace

STORE = python_shop(settings.PROJECT / "store_app")
HEALTH_CENTER = "health-center-"  # complaints about the real app start with this
NAMES = [
    "refund-cents-missing",
    "refund-too-small",
    "sold-out-but-was-not",
    "bulk-price-missing",
    "coupon-refused-at-payment",
]


def load(name: str):
    return import_module(f"bugs.{name.replace('-', '_')}")


def open_app(name: str) -> Workspace:
    """A private copy of the right shop for this complaint, with its bug planted."""
    if name.startswith(HEALTH_CENTER):
        return Workspace(health_center(name.removeprefix(HEALTH_CENTER)))
    return Workspace(STORE, load(name).PLANT) if name in NAMES else Workspace()


def hidden_test(name: str) -> Path:
    if name.startswith(HEALTH_CENTER):
        return settings.PROJECT / "hidden_tests" / "health_center.test.js"
    file = "test_store_app" if name in NAMES else f"test_{name.replace('-', '_')}"
    return settings.PROJECT / "hidden_tests" / f"{file}.py"
