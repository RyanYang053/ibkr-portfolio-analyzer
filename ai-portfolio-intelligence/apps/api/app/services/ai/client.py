"""Text generation behind one small interface, for whichever provider the user picked.

AI is optional. Every figure in the app is computed without it, and callers fall back to
deterministic text when no provider is configured. Four choices are supported:

* ``ollama``: a model running on this computer. Nothing leaves the device.
* ``openai``: any OpenAI-compatible endpoint (OpenAI, DeepSeek, OpenRouter, LM Studio, ...).
* ``anthropic``: Claude, through the official SDK (optional dependency).
* ``gemini``: Google Gemini.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import asdict, dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

from app.core.config import settings

ProviderName = Literal["ollama", "openai", "anthropic", "gemini"]

AI_SETTING = "ai_provider"
AI_SECRET = "ai_api_key"
DEFAULT_MODELS: dict[str, str] = {
    "ollama": "llama3.2",
    "openai": "gpt-5-mini",
    "anthropic": "claude-opus-5-6",
    "gemini": "gemini-2.5-flash",
}
DEFAULT_BASE_URLS: dict[str, str] = {
    "ollama": "http://127.0.0.1:11434/v1",
    "openai": "https://api.openai.com/v1",
}
_KEY_VARIABLES = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

# Used when the operating system has no keychain (a container, a headless server).
_session_key: str | None = None


class AIProviderError(RuntimeError):
    """The provider refused the request or returned nothing usable."""


# Older name, still raised for Gemini failures.
GeminiAPIError = AIProviderError


@dataclass(frozen=True)
class AIConfig:
    provider: str
    model: str
    base_url: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return asdict(self)


class AIClient:
    """Common behaviour. Subclasses implement :meth:`_complete`."""

    provider = "none"

    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.last_grounding_used = False

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def generate_text(
        self, prompt: str, system_instruction: str | None = None, tools: list[dict[str, Any]] | None = None
    ) -> str:
        self._require_configured()
        return self._complete(prompt, system=system_instruction, schema=None, as_json=False, tools=tools)

    def generate_json(
        self,
        prompt: str,
        response_schema: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        self._require_configured()
        return _parse_json_text(self._complete(prompt, system=None, schema=response_schema, as_json=True, tools=tools))

    def _require_configured(self) -> None:
        if not self.configured:
            raise RuntimeError(f"No API key is configured for {self.provider}")

    def _complete(
        self,
        prompt: str,
        *,
        system: str | None,
        schema: dict[str, Any] | None,
        as_json: bool,
        tools: list[dict[str, Any]] | None,
    ) -> str:
        raise NotImplementedError


class NoAIClient(AIClient):
    def __init__(self) -> None:
        super().__init__(model="none")


def _json_instructions(schema: dict[str, Any] | None) -> str:
    text = "Reply with one JSON object and nothing else."
    if schema:
        text += " It must match this schema:\n" + json.dumps(schema, sort_keys=True)
    return text


class OpenAICompatibleClient(AIClient):
    """Chat Completions, the format local model servers and most hosted providers accept."""

    provider = "openai"

    @property
    def configured(self) -> bool:
        return bool(self.base_url) and (bool(self.api_key) or is_local_address(self.base_url or ""))

    def _complete(self, prompt, *, system, schema, as_json, tools) -> str:
        instructions = [part for part in (system, _json_instructions(schema) if as_json else None) if part]
        messages = [{"role": "system", "content": "\n\n".join(instructions)}] if instructions else []
        messages.append({"role": "user", "content": prompt})
        payload: dict[str, Any] = {"model": self.model, "messages": messages}
        if as_json:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        data = _post(f"{(self.base_url or '').rstrip('/')}/chat/completions", headers, payload, self.provider)
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(f"{self.provider} returned a reply without text") from exc
        return _require_text(text, self.provider)


class OllamaClient(OpenAICompatibleClient):
    provider = "ollama"


class AnthropicClient(AIClient):
    provider = "anthropic"

    def _complete(self, prompt, *, system, schema, as_json, tools) -> str:
        try:
            import anthropic
        except ImportError as exc:
            raise AIProviderError("Claude needs one extra package: pip install anthropic") from exc

        instructions = "\n\n".join(
            part for part in (system, _json_instructions(schema) if as_json else None) if part
        )
        client = anthropic.Anthropic(api_key=self.api_key, timeout=max(settings.ai_timeout_seconds, 120.0))
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 16_000,
            "messages": [{"role": "user", "content": prompt}],
        }
        if instructions:
            request["system"] = instructions
        try:
            message = client.messages.create(**request)
        except anthropic.AuthenticationError as exc:
            raise AIProviderError("Anthropic rejected the API key") from exc
        except anthropic.NotFoundError as exc:
            raise AIProviderError(f"Anthropic does not offer a model called {self.model}") from exc
        except anthropic.RateLimitError as exc:
            raise AIProviderError("Anthropic's rate limit was reached. Try again shortly.") from exc
        except anthropic.APIStatusError as exc:
            raise AIProviderError(f"Anthropic API {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise AIProviderError("Could not reach the Anthropic API") from exc
        if message.stop_reason == "refusal":
            raise AIProviderError("The model declined this request")
        text = "\n".join(block.text for block in message.content if block.type == "text")
        return _require_text(text, self.provider)


class GeminiClient(AIClient):
    provider = "gemini"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        super().__init__(
            model=model or os.getenv("GEMINI_MODEL") or settings.gemini_model,
            api_key=api_key or os.getenv("GEMINI_API_KEY") or settings.gemini_api_key,
        )

    def _complete(self, prompt, *, system, schema, as_json, tools) -> str:
        generation: dict[str, Any] = {"temperature": 0.2 if as_json else 0.4, "topP": 0.8}
        if as_json:
            generation["responseMimeType"] = "application/json"
        if schema:
            generation["responseSchema"] = schema
        payload: dict[str, Any] = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": generation}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            payload["tools"] = tools
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        data = _post(url, {"x-goog-api-key": self.api_key or ""}, payload, "Gemini")
        candidate = (data.get("candidates") or [{}])[0]
        grounding = candidate.get("groundingMetadata") or {}
        self.last_grounding_used = bool(grounding.get("webSearchQueries") or grounding.get("searchEntryPoint"))
        parts = (candidate.get("content") or {}).get("parts") or []
        return _require_text("\n".join(part["text"] for part in parts if part.get("text")), "Gemini")


def _post(url: str, headers: dict[str, str], payload: dict[str, Any], label: str) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=settings.ai_timeout_seconds) as client:
            response = client.post(url, headers={**headers, "Content-Type": "application/json"}, json=payload)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise AIProviderError(_error_message(exc.response, label)) from exc
            return response.json()
    except httpx.TimeoutException as exc:
        raise AIProviderError(f"{label} did not answer within {settings.ai_timeout_seconds:.0f} seconds") from exc
    except httpx.TransportError as exc:
        hint = " Is the Ollama app running?" if label == "ollama" else ""
        raise AIProviderError(f"Could not reach {label} ({type(exc).__name__}).{hint}") from exc


def _error_message(response: httpx.Response, label: str) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, list) and payload:
        payload = payload[0]
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and error.get("message"):
        status = f" {error['status']}" if error.get("status") else ""
        return f"{label} API {response.status_code}{status}: {error['message']}"
    if isinstance(error, str):
        return f"{label} API {response.status_code}: {error}"
    text = response.text.strip()
    return f"{label} API {response.status_code}: {text[:500] or 'request rejected without an error body'}"


def _require_text(text: Any, label: str) -> str:
    if not isinstance(text, str) or not text.strip():
        raise AIProviderError(f"{label} returned an empty reply")
    return text.strip()


def _parse_json_text(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL)
    if fenced:
        cleaned = fenced.group(1)
    elif not cleaned.startswith("{") and "{" in cleaned:
        # Small local models like to introduce the object with a sentence.
        cleaned = cleaned[cleaned.index("{") : cleaned.rindex("}") + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("The model's JSON reply must be an object")
    return parsed


# --- configuration -------------------------------------------------------------------


def is_local_address(url: str) -> bool:
    """True for this computer or a private network address."""
    host = (urlsplit(url).hostname or "").lower()
    if host in {"localhost", "host.docker.internal"} or host.endswith(".local"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private


def validate_base_url(url: str) -> str:
    """Portfolio context may only travel unencrypted inside the user's own network."""
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Enter a full address such as http://127.0.0.1:11434/v1")
    if parts.scheme == "http" and not is_local_address(url):
        raise ValueError("Use https:// for a server outside your own network")
    return url.strip().rstrip("/")


def _stored_config() -> AIConfig | None:
    from app.db.app_settings_repo import get_setting

    try:
        stored = get_setting(settings.desktop_owner_id, AI_SETTING)
    except Exception:  # noqa: BLE001 - an unreadable setting means AI is simply off
        return None
    if not isinstance(stored, dict) or stored.get("provider") not in DEFAULT_MODELS:
        return None
    return AIConfig(stored["provider"], stored.get("model") or DEFAULT_MODELS[stored["provider"]], stored.get("base_url"))


def _stored_key() -> str | None:
    if _session_key:
        return _session_key
    from app.services.secrets.secret_store import get_secret_store

    try:
        return get_secret_store().get(AI_SECRET)
    except Exception:  # noqa: BLE001 - no usable keychain on this machine
        return None


def save_ai_config(
    provider: str, *, model: str | None = None, base_url: str | None = None, api_key: str | None = None
) -> dict[str, object]:
    """Save the provider choice. The key goes to the OS keychain, or stays in memory without one."""
    global _session_key
    from app.db.app_settings_repo import set_setting
    from app.services.secrets.secret_store import get_secret_store

    if provider not in DEFAULT_MODELS:
        raise ValueError(f"Unknown AI provider: {provider}")
    address = None
    if provider in DEFAULT_BASE_URLS:
        address = validate_base_url(base_url or DEFAULT_BASE_URLS[provider])
    previous = _stored_config()
    config = AIConfig(provider, (model or "").strip() or DEFAULT_MODELS[provider], address)
    changed_destination = previous is None or (previous.provider, previous.base_url) != (provider, address)
    if api_key or changed_destination:
        # A key belongs to one provider; never send it to a different one.
        _session_key = None
        try:
            get_secret_store().delete(AI_SECRET)
        except Exception:  # noqa: BLE001
            pass
    storage = "none"
    if api_key:
        try:
            get_secret_store().set(AI_SECRET, api_key.strip())
            storage = "keychain"
        except Exception:  # noqa: BLE001
            _session_key = api_key.strip()
            storage = "memory"
    set_setting(settings.desktop_owner_id, AI_SETTING, config.as_dict())
    return {**config.as_dict(), "key_storage": storage}


def clear_ai_config() -> None:
    global _session_key
    from app.db.app_settings_repo import set_setting
    from app.services.secrets.secret_store import get_secret_store

    _session_key = None
    try:
        get_secret_store().delete(AI_SECRET)
    except Exception:  # noqa: BLE001
        pass
    set_setting(settings.desktop_owner_id, AI_SETTING, None)


def create_ai_client() -> AIClient:
    """The configured provider, or a client whose ``configured`` is False."""
    config = _stored_config()
    if config is None:
        environment_client = GeminiClient()
        return environment_client if environment_client.configured else NoAIClient()
    key = _stored_key() or os.getenv(_KEY_VARIABLES.get(config.provider, ""), "") or None
    if config.provider == "gemini":
        return GeminiClient(api_key=key, model=config.model)
    if config.provider == "anthropic":
        return AnthropicClient(config.model, key)
    if config.provider == "ollama":
        return OllamaClient(config.model, key, config.base_url)
    return OpenAICompatibleClient(config.model, key, config.base_url)
