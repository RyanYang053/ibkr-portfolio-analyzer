"""Provider choice, key handling and the request each provider receives."""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.ai import client as ai
from app.services.secrets import secret_store
from app.services.secrets.os_keychain import MemorySecretBackend


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai.settings, "gemini_api_key", None)
    monkeypatch.setattr(ai, "_session_key", None)
    store = secret_store.SecretStore(MemorySecretBackend())
    monkeypatch.setattr(secret_store, "_store", store)
    return store


@pytest.fixture
def wire(monkeypatch):
    """Capture outgoing requests and answer them."""
    seen: list[httpx.Request] = []
    reply: dict[str, object] = {"choices": [{"message": {"content": "hello"}}]}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=reply)

    real = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(handler), **kwargs))
    return SimpleNamespace(seen=seen, reply=reply)


def test_ai_is_off_until_the_user_chooses_a_provider():
    client = ai.create_ai_client()
    assert client.configured is False
    status = TestClient(app).get("/ai/status").json()
    assert (status["provider"], status["mode"]) == ("none", "deterministic_fallback")


def test_ollama_needs_no_key_and_stays_on_this_computer(wire):
    ai.save_ai_config("ollama", model="qwen3")
    client = ai.create_ai_client()
    assert client.configured
    assert client.generate_text("question", "rules") == "hello"
    request = wire.seen[0]
    assert str(request.url) == "http://127.0.0.1:11434/v1/chat/completions"
    assert "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["model"] == "qwen3"
    assert body["messages"] == [{"role": "system", "content": "rules"}, {"role": "user", "content": "question"}]


def test_openai_compatible_endpoint_with_key(wire):
    ai.save_ai_config("openai", model="deepseek-chat", base_url="https://api.deepseek.com/v1/", api_key="sk-test-123")
    wire.reply["choices"] = [{"message": {"content": 'Sure! {"a": 1}'}}]
    assert ai.create_ai_client().generate_json("q", response_schema={"type": "object"}) == {"a": 1}
    request = wire.seen[0]
    assert str(request.url) == "https://api.deepseek.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sk-test-123"
    assert json.loads(request.content)["response_format"] == {"type": "json_object"}


def test_a_key_is_never_sent_to_another_provider(isolated):
    ai.save_ai_config("openai", api_key="sk-openai-key")
    ai.save_ai_config("openai", base_url="https://elsewhere.example/v1")
    assert isolated.get("ai_api_key") is None
    assert ai.create_ai_client().configured is False


def test_changing_only_the_model_keeps_the_key():
    ai.save_ai_config("openai", api_key="sk-openai-key")
    ai.save_ai_config("openai", model="another-model")
    client = ai.create_ai_client()
    assert (client.model, client.api_key) == ("another-model", "sk-openai-key")


def test_key_stays_in_memory_when_there_is_no_keychain(monkeypatch):
    def unavailable():
        raise RuntimeError("no keychain")

    monkeypatch.setattr(secret_store, "get_secret_store", unavailable)
    saved = ai.save_ai_config("gemini", api_key="AIza-test-key")
    assert saved["key_storage"] == "memory"
    assert "AIza-test-key" not in json.dumps(saved)
    assert ai.create_ai_client().api_key == "AIza-test-key"


@pytest.mark.parametrize("url", ["http://example.com/v1", "ftp://127.0.0.1", "nonsense", "https://user:pw@host/v1"])
def test_unsafe_addresses_are_refused(url):
    with pytest.raises(ValueError):
        ai.validate_base_url(url)


def test_configure_endpoint_works_in_the_desktop_app_and_hides_the_key(monkeypatch):
    monkeypatch.setattr(ai.settings, "environment", "desktop")
    client = TestClient(app)
    response = client.post("/ai/configure", json={"provider": "openai", "api_key": "sk-secret-value"})
    assert response.status_code == 200
    assert response.json()["key_storage"] == "keychain"
    assert "sk-secret-value" not in response.text + client.get("/ai/status").text
    assert client.request("DELETE", "/ai/configure").json()["configured"] is False


def test_unreachable_ollama_gives_a_useful_message(monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("refused")

    real = httpx.Client
    monkeypatch.setattr(ai.httpx, "Client", lambda **kwargs: real(transport=httpx.MockTransport(refuse), **kwargs))
    client = TestClient(app)
    client.post("/ai/configure", json={"provider": "ollama"})
    response = client.post("/ai/test")
    assert response.status_code == 502
    assert "Is the Ollama app running?" in response.json()["detail"]


def test_claude_request_and_refusal(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    import httpx2

    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        refusal = len(bodies) > 1
        return httpx2.Response(
            200,
            json={
                "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
                "content": [] if refusal else [{"type": "text", "text": '{"ok": true}'}],
                "stop_reason": "refusal" if refusal else "end_turn", "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    real = anthropic.Anthropic
    monkeypatch.setattr(
        anthropic,
        "Anthropic",
        lambda **kwargs: real(
            http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)), max_retries=0, **kwargs
        ),
    )
    client = ai.AnthropicClient("claude-opus-5-6", "sk-ant-test")
    assert client.generate_json("question") == {"ok": True}
    assert bodies[0]["model"] == "claude-opus-5-6"
    assert "temperature" not in bodies[0]
    with pytest.raises(ai.AIProviderError, match="declined"):
        client.generate_text("question")
