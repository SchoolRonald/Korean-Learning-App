import logging

import pytest

from app import jev, llm, word_types


class NoKeyClient:
    api_key = None
    auth_token = None
    credentials = None


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never reach the real API, even with a key in .env. Tests that need AI output
    install their own fake client or fake call_json on top of this."""
    monkeypatch.setattr(llm.log, "handlers",
                        [h for h in llm.log.handlers if not isinstance(h, logging.FileHandler)])
    monkeypatch.setattr(jev, "_paused_until", 0.0)
    monkeypatch.setattr(word_types, "ai_types", lambda words: {})
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.setattr(llm.anthropic, "Anthropic", lambda *args, **kwargs: NoKeyClient())
    monkeypatch.delenv("JEV_API_KEY", raising=False)
    monkeypatch.delenv("KRDICT_API_KEY", raising=False)
