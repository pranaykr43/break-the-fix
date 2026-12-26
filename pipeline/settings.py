"""Every setting in one place."""

import os
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
APP = PROJECT / "sample_app"
HEALTH_CENTER = Path(os.environ.get("HEALTH_CENTER", PROJECT.parent / "health-center"))
GITHUB_REPO = os.environ.get("HEALTH_CENTER_REPO", "pranaykr43/IITI_HEALTH_CENTER")  # where repairs are proposed
SCENARIOS = PROJECT / "scenarios"  # one file for each app
PROMPTS = PROJECT / "pipeline" / "prompts"
OUTPUT = PROJECT / "output"

# The first model is used unless it is busy or over its limit; then the next one takes over.
MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]

# Hard limits. These always apply, whatever the watcher's points say.
MAX_REPRODUCTION_TRIES = 3
MAX_FIX_ROUNDS = 3
MAX_TOOL_CALLS_PER_AGENT = 25
MAX_MODEL_CALLS_PER_RUN = 70
MAX_WAITS = 5  # one-minute waits per run when every model is busy
TEST_TIMEOUT_SECONDS = 20
MODEL_TIMEOUT_SECONDS = 45
