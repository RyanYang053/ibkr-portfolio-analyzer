"""The assistant answers from calculated figures, and shares only what the user allows."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.ai import assistant
from app.services.ai.client import AIProviderError


class FakeClient:
    provider, model, configured = "openai_compatible", "test-model", True

    def __init__(self, base_url: str, reply: str | Exception = "fine") -> None:
        self.base_url, self.reply, self.prompts = base_url, reply, []

    def generate_text(self, prompt, system_instruction=None, tools=None):
        self.prompts.append(json.loads(prompt))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "broker_mode", "mock_ibkr_readonly")
    return TestClient(app)


def _ask(client, message, **extra):
    answer = client.post("/ai/chat?account_id=all", json={"message": message, **extra})
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.mark.parametrize(
    ("question", "expected", "absent"),
    [
        ("What is my biggest risk?", "### Risk", "### Income"),
        ("How much dividend income do I get?", "### Income", "### Risk"),
        ("Did I beat the S&P?", "### Performance", "### Taxes"),
        ("Any losses to harvest for tax?", "### Taxes", "### Income"),
        ("Tell me about NVDA", "### NVDA", "### Performance"),
        ("我最大的风险是什么？", "### 风险", "### Risk"),
        ("今年分红多少？", "### 收入", "### 风险"),
        ("hello", "### Allocation", "### Taxes"),
    ],
)
def test_questions_are_answered_without_a_provider(client, question, expected, absent):
    result = _ask(client, question)
    assert result["provider"] is None
    assert expected in result["response"] and absent not in result["response"]
    assert "None" not in result["response"]


@pytest.mark.parametrize(
    ("base_url", "choice", "shared"),
    [
        ("https://api.example.com/v1", None, False),
        ("https://api.example.com/v1", True, True),
        ("http://127.0.0.1:11434/v1", None, True),
        ("http://127.0.0.1:11434/v1", False, False),
    ],
)
def test_amounts_stay_home_unless_allowed(client, monkeypatch, base_url, choice, shared):
    fake = FakeClient(base_url)
    monkeypatch.setattr(assistant, "create_ai_client", lambda: fake)
    result = _ask(client, "How am I doing?", share_amounts=choice)
    assert result["amounts_shared"] is shared and result["response"] == "fine"
    data = fake.prompts[0]["portfolio_data"]
    assert ("net_liquidation" in data["overview"]) is shared
    assert "accounts" not in data["overview"]
    assert data["positions"]["positions"][0]["weight_percent"] > 0
    text = json.dumps(data)
    assert ('"loss"' in text) is shared
    assert "Demo US Margin" not in text and "MOCK-001" not in text and "Account 1" in text


def test_a_failing_provider_falls_back_to_calculated_figures(client, monkeypatch):
    monkeypatch.setattr(assistant, "create_ai_client", lambda: FakeClient("https://x.example", AIProviderError("quota used up")))
    result = _ask(client, "What is my biggest risk?")
    assert result["error"] == "quota used up" and "### Risk" in result["response"]


def test_only_real_mentions_count_as_tickers():
    held = ["IT", "KO", "NVDA", "ALL"]
    assert assistant.mentioned_symbols("is it all about nvda?", held) == ["NVDA"]
    assert assistant.mentioned_symbols("Is KO fine?", held) == ["KO"]


def test_invalid_questions_are_rejected(client):
    assert client.post("/ai/chat", json={"message": ""}).status_code == 422
    assert client.post("/ai/chat", json={"message": "x", "history": [{"role": "system", "content": "y"}]}).status_code == 422


def test_reports_with_dates_can_be_stored(client):
    """Both AI reports used to fail when saved, because they hold timestamps."""
    assert client.post("/ai/analyze-portfolio?account_id=all").status_code == 200
    assert client.post("/ai/analyze-stock/AAPL?account_id=all").status_code == 200
