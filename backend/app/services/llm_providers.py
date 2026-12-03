"""The LLMs a person can bring their own key for, to write outreach drafts: Gemini, OpenAI, Anthropic (Claude) and any
OpenAI-compatible service (Groq, OpenRouter, Together, a local gateway...). Each writer has the one method drafting
needs, `_generate(prompt, temperature) -> str`, the same shape as llm.GeminiClassifier.

Keys arrive with a single draft request and live only as long as it: nothing here stores, logs or echoes them, and
error messages never include them.
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

from .llm import GeminiClassifier, LLMUnavailable

PROVIDERS = ("gemini", "openai", "anthropic", "openai_compatible")
DEFAULT_MODELS = {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-opus-5-5"}  # OpenAI: the person names one
OPENAI_URL = "https://api.openai.com/v1"
# Claude models that accept Anthropic's server-side refusal fallback ("default" routes by refusal category)
CLAUDE_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
TIMEOUT = 90


@dataclass
class LLMChoice:
    provider: str
    api_key: str
    model: str = ""
    base_url: str = ""


def _public_https(url: str) -> str:
    """An OpenAI-compatible base URL must be https and point at a public host, so a draft request can't be used to
    make the server call something on its own network."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("the base URL must start with https://")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
    except socket.gaierror:
        raise ValueError(f"can't find the host {parsed.hostname}") from None
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("the base URL must be a public service")
    return url.strip().rstrip("/")


class OpenAICompatibleWriter:
    """OpenAI's Chat Completions API, or any service that speaks it at another base URL."""

    def __init__(self, api_key: str, model: str, base_url: str = OPENAI_URL, session: Optional[requests.Session] = None):
        self.api_key, self.model, self.base_url = api_key, model, base_url.rstrip("/")
        self.session = session or requests.Session()

    def _post(self, body: dict) -> requests.Response:
        try:
            return self.session.post(f"{self.base_url}/chat/completions", json=body, timeout=TIMEOUT,
                                     headers={"Authorization": f"Bearer {self.api_key}"})
        except requests.RequestException as exc:
            raise LLMUnavailable(f"couldn't reach the service ({type(exc).__name__})") from None

    def _generate(self, prompt: str, temperature: float = 0.0) -> str:
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "temperature": temperature,
                "response_format": {"type": "json_object"}}
        resp = self._post(body)
        if resp.status_code == 400:  # some models or services reject JSON mode or a temperature: ask plainly
            resp = self._post({"model": self.model, "messages": body["messages"]})
        _raise_for_status(resp)
        try:
            return resp.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ValueError(f"unusable reply: {exc}") from None


class AnthropicWriter:
    """Claude, through Anthropic's official SDK."""

    def __init__(self, api_key: str, model: str, client=None):
        import anthropic

        self.model = model
        self.client = client or anthropic.Anthropic(api_key=api_key, max_retries=1, timeout=TIMEOUT)

    def _generate(self, prompt: str, temperature: float = 0.0) -> str:
        # `temperature` is not sent: current Claude models reject sampling parameters. Variety comes from the model.
        import anthropic

        request = {"model": self.model, "max_tokens": 8000, "output_config": {"effort": "low"},
                   "messages": [{"role": "user", "content": prompt}]}
        if self.model in CLAUDE_FALLBACK_MODELS:  # if the model declines, Anthropic retries on a fallback model
            request.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        try:
            try:
                response = self.client.beta.messages.create(**request)
            except anthropic.BadRequestError:  # an older or smaller model without effort control or fallbacks
                plain = {k: v for k, v in request.items() if k not in ("output_config", "betas", "fallbacks")}
                response = self.client.beta.messages.create(**plain)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
            raise LLMUnavailable("the API key was rejected") from None
        except anthropic.NotFoundError:
            raise LLMUnavailable(f"model {self.model} wasn't found") from None
        except anthropic.RateLimitError:
            raise LLMUnavailable("rate limit or quota reached") from None
        except anthropic.BadRequestError as exc:
            raise ValueError(f"request refused: {exc.message}") from None
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise LLMUnavailable(f"HTTP {exc.status_code}") from None
            raise ValueError(f"HTTP {exc.status_code}") from None
        except anthropic.APIConnectionError:
            raise LLMUnavailable("couldn't reach Anthropic") from None
        if response.stop_reason == "refusal":
            raise ValueError("the model declined to write this draft")
        return "".join(block.text for block in response.content if block.type == "text")


def _raise_for_status(resp: requests.Response) -> None:
    if resp.status_code in (401, 403):
        raise LLMUnavailable("the API key was rejected")
    if resp.status_code == 404:
        raise LLMUnavailable("the model or address wasn't found")
    if resp.status_code == 429:
        raise LLMUnavailable("rate limit or quota reached")
    if resp.status_code >= 500:
        raise LLMUnavailable(f"HTTP {resp.status_code}")
    if not resp.ok:
        raise ValueError(f"HTTP {resp.status_code}")


def make_writer(choice: LLMChoice):
    """A writer for someone's own key. ValueError (with a message safe to show) when the choice is incomplete."""
    provider, key, model = choice.provider, (choice.api_key or "").strip(), (choice.model or "").strip()
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider: {provider}")
    if not key:
        raise ValueError("an API key is needed")
    if provider == "gemini":
        return GeminiClassifier(key, model or DEFAULT_MODELS["gemini"], timeout=TIMEOUT)
    if provider == "anthropic":
        return AnthropicWriter(key, model or DEFAULT_MODELS["anthropic"])
    if not model:
        raise ValueError("name the model to use (for example the one your account offers)")
    base = OPENAI_URL if provider == "openai" else _public_https(choice.base_url)
    return OpenAICompatibleWriter(key, model, base)
