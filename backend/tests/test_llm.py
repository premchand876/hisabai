import logging

import httpx

from app.ai.llm import rephrase
from app.core.config import settings


class _Response:
    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": "Grounded rephrasing."}}]}


def _configure_llm(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "llm_model", "gemini-test")
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(
        settings, "llm_base_url",
        "https://generativelanguage.googleapis.com/v1beta/openai/")


def test_rephrase_sends_only_grounded_answer_with_sufficient_timeout(monkeypatch):
    _configure_llm(monkeypatch)
    request = {}

    def post(url, **kwargs):
        request["url"] = url
        request.update(kwargs)
        return _Response()

    monkeypatch.setattr("app.ai.llm.httpx.post", post)

    answer = "Bilal Stores owes PKR 40,000."
    assert rephrase(grounded_answer=answer, language="English") == \
        "Grounded rephrasing."
    assert request["timeout"] >= 30
    assert request["json"]["messages"][1]["content"] == answer
    assert "Tool results:" not in request["json"]["messages"][1]["content"]


def test_rephrase_logs_timeout_without_exposing_credentials(monkeypatch, caplog):
    _configure_llm(monkeypatch)

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("request failed")

    monkeypatch.setattr("app.ai.llm.httpx.post", timeout)

    with caplog.at_level(logging.WARNING, logger="hisabai.ai.llm"):
        assert rephrase(
            grounded_answer="Grounded answer.", language="English") is None

    assert "ReadTimeout" in caplog.text
    assert settings.llm_api_key not in caplog.text
