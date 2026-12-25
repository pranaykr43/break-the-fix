"""Switching to a backup model when one is busy."""

import asyncio

import httpx
import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import errors, types

from pipeline import settings
from pipeline.models import ModelWithBackups, load_key


class Fake(BaseLlm):
    error: object = None

    async def generate_content_async(self, llm_request, stream=False):
        if self.error:
            raise self.error
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=llm_request.model)]))


def api_error(code):
    return errors.APIError(code, {"error": {"code": code, "message": "x", "status": "X"}})


def ask(*fakes):
    switches = []
    model = ModelWithBackups(model=fakes[0].model, models=list(fakes), on_switch=switches.append)

    async def go():
        return [r.content.parts[0].text async for r in model.generate_content_async(LlmRequest())]

    return asyncio.run(go()), switches


@pytest.mark.parametrize("error", [api_error(503), api_error(429), httpx.ReadTimeout("slow")])
def test_busy_model_is_replaced(error):
    answers, switches = ask(Fake(model="a", error=error), Fake(model="b"))
    assert answers == ["b"]
    assert len(switches) == 1


def test_working_model_is_kept():
    assert ask(Fake(model="a"), Fake(model="b")) == (["a"], [])


def test_wrong_key_is_not_hidden_by_switching():
    with pytest.raises(errors.APIError):
        ask(Fake(model="a", error=api_error(400)), Fake(model="b"))


def test_all_busy_is_an_error():
    with pytest.raises(errors.APIError):
        ask(Fake(model="a", error=api_error(503)), Fake(model="b", error=api_error(503)))


class BusyOnce(Fake):
    async def generate_content_async(self, llm_request, stream=False):
        error, self.error = self.error, None
        if error:
            raise error
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=llm_request.model)]))


def wait_model(error, waits):
    model = BusyOnce(model="a", error=error)
    return ModelWithBackups(model="a", models=[model], on_switch=lambda text: None, waits_left=waits, wait_seconds=0)


async def first_answer(model):
    return [r.content.parts[0].text async for r in model.generate_content_async(LlmRequest())]


def test_waits_when_every_model_is_busy():
    assert asyncio.run(first_answer(wait_model(api_error(429), waits=1))) == ["a"]


def test_does_not_wait_for_a_daily_limit():
    daily = errors.APIError(429, {"error": {"code": 429, "message": "GenerateRequestsPerDayPerProject", "status": "X"}})
    with pytest.raises(errors.APIError):
        asyncio.run(first_answer(wait_model(daily, waits=1)))


def test_missing_key_stops_with_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "PROJECT", tmp_path)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="env.example"):
        load_key()


def test_key_is_read_from_the_env_file(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "PROJECT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "")  # an empty value counts as missing
    (tmp_path / ".env").write_text("GOOGLE_API_KEY=\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_key()
    monkeypatch.delenv("GOOGLE_API_KEY")
    (tmp_path / ".env").write_text("GOOGLE_API_KEY=practice\n", encoding="utf-8")
    load_key()
