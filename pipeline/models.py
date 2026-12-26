"""Gemini with backups: if one model is busy or over its limit, use the next one.

When every model is busy, wait a minute and start again from the first. Free limits are
mostly per minute, so waiting is usually enough.
"""

import asyncio
import os
from collections.abc import Callable

import httpx
from dotenv import dotenv_values
from google.adk.models import BaseLlm, Gemini
from google.adk.models.base_llm import LlmCapabilities
from google.genai import errors, types

from pipeline import settings

BUSY = {408, 429, 500, 502, 503, 504}


def load_key() -> None:
    """Read the key from .env, or stop with a clear message before any work starts."""
    for name, value in dotenv_values(settings.PROJECT / ".env").items():
        # Only what Gemini needs. The key for GitHub stays in the file until pull_request.py asks for it.
        if value and name.startswith(("GOOGLE_", "GEMINI_")):
            os.environ.setdefault(name, value)
    if not (os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")):
        raise SystemExit("No Gemini key found. Copy .env.example to .env and put your key in it. The README says where to get one.")


class ModelWithBackups(BaseLlm):
    """Tries each model in order, and stays on the one that works."""

    models: list[BaseLlm]
    current: int = 0
    on_switch: Callable[[str], None] = print
    waits_left: int = 0
    wait_seconds: float = 60

    @classmethod
    def gemini(cls, names: list[str], on_switch: Callable[[str], None]) -> "ModelWithBackups":
        retry = types.HttpRetryOptions(attempts=2, initial_delay=3, http_status_codes=sorted(BUSY))
        models = [Gemini(model=name, retry_options=retry) for name in names]
        return cls(model=names[0], models=models, on_switch=on_switch, waits_left=settings.MAX_WAITS)

    @property
    def capabilities(self) -> LlmCapabilities:
        # Claim only what every model can do, so a switch never breaks a request.
        return LlmCapabilities(
            output_schema_and_tools=all(m.capabilities.output_schema_and_tools for m in self.models)
        )

    async def generate_content_async(self, llm_request, stream=False):
        while True:
            model = self.models[self.current]
            llm_request.model = model.model
            try:
                # Collect first: a half-finished answer must not be followed by a second one.
                responses = [r async for r in model.generate_content_async(llm_request, stream)]
            except (errors.APIError, httpx.TransportError) as error:
                code = getattr(error, "code", None)
                is_busy = isinstance(error, httpx.TransportError) or code in BUSY
                if not is_busy:
                    raise
                if self.models[self.current] is not model:
                    continue  # another agent, working at the same time, already switched
                problem = f"{model.model} is busy ({code or type(error).__name__})"
                if self.current + 1 < len(self.models):
                    self.current += 1
                    self.on_switch(f"{problem}, switching to {self.models[self.current].model}")
                elif self.waits_left > 0 and "PerDay" not in str(error):
                    self.waits_left -= 1
                    self.current = 0
                    self.on_switch(f"{problem}, waiting {self.wait_seconds:.0f} seconds")
                    await asyncio.sleep(self.wait_seconds)
                else:
                    raise
                continue
            for response in responses:
                yield response
            return
