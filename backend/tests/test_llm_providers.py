import anthropic
import httpx
import pytest

from app.services.llm import GeminiClassifier, LLMUnavailable
from app.services.llm_providers import AnthropicWriter, LLMChoice, OpenAICompatibleWriter, make_writer

KEY = "sk-test-0123456789"


def test_choices_are_checked_before_any_request():
    with pytest.raises(ValueError, match="API key"):
        make_writer(LLMChoice("openai", "  "))
    with pytest.raises(ValueError, match="model"):
        make_writer(LLMChoice("openai", KEY))  # OpenAI needs a named model
    with pytest.raises(ValueError, match="https"):
        make_writer(LLMChoice("openai_compatible", KEY, "llama", "http://api.example.com/v1"))
    for internal in ("https://localhost/v1", "https://127.0.0.1/v1", "https://10.0.0.5/v1", "https://169.254.169.254/v1"):
        with pytest.raises(ValueError, match="public"):  # a draft can't make the server call its own network
            make_writer(LLMChoice("openai_compatible", KEY, "llama", internal))
    gemini = make_writer(LLMChoice("gemini", KEY))
    assert isinstance(gemini, GeminiClassifier) and gemini.model == "gemini-3.5-flash-lite"
    assert make_writer(LLMChoice("anthropic", KEY)).model == "claude-opus-5-5"


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self.ok, self.body = status, status < 400, body or {}

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.sent = list(responses), []

    def post(self, url, json=None, timeout=None, headers=None):
        self.sent.append((url, json, headers))
        return self.responses.pop(0)


def test_openai_compatible_falls_back_to_a_plain_request_and_hides_the_key_in_errors():
    ok = Resp(200, {"choices": [{"message": {"content": '{"subject": "", "body": "Hi"}'}}]})
    session = FakeSession(Resp(400), ok)
    writer = OpenAICompatibleWriter(KEY, "llama-3.3-70b", "https://api.groq.com/openai/v1", session)
    assert writer._generate("write", temperature=0.7) == '{"subject": "", "body": "Hi"}'
    (url, first, headers), (_, second, _) = session.sent
    assert url == "https://api.groq.com/openai/v1/chat/completions" and headers["Authorization"] == f"Bearer {KEY}"
    assert first["response_format"] == {"type": "json_object"} and "response_format" not in second  # retried plainly
    with pytest.raises(LLMUnavailable) as err:
        OpenAICompatibleWriter(KEY, "gpt", session=FakeSession(Resp(401)))._generate("x")
    assert KEY not in str(err.value) and "rejected" in str(err.value)


class Block:
    def __init__(self, type_, text=""):
        self.type, self.text = type_, text


class Message:
    def __init__(self, stop_reason="end_turn", blocks=None):
        self.stop_reason = stop_reason
        self.content = blocks if blocks is not None else [Block("thinking"), Block("text", '{"body": "Hi"}')]


class FakeClaude:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.beta = self
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def bad_request():
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.BadRequestError("effort not supported", response=httpx.Response(400, request=request), body=None)


def test_claude_uses_the_sdk_with_low_effort_and_the_refusal_fallback():
    client = FakeClaude(Message())
    writer = AnthropicWriter(KEY, "claude-opus-5-5", client=client)
    assert writer._generate("write", temperature=0.7) == '{"body": "Hi"}'  # text blocks only, thinking skipped
    (call,) = client.calls
    assert call["model"] == "claude-opus-5-5" and call["output_config"] == {"effort": "low"}
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert "temperature" not in call  # current Claude models reject sampling parameters


def test_claude_retries_without_extras_for_older_models_and_reports_refusals():
    client = FakeClaude(bad_request(), Message())
    AnthropicWriter(KEY, "claude-haiku-4-5", client=client)._generate("write")
    assert "fallbacks" not in client.calls[0]  # not offered on this model
    assert "output_config" in client.calls[0] and "output_config" not in client.calls[1]
    with pytest.raises(ValueError, match="declined"):
        AnthropicWriter(KEY, "claude-opus-5-5", client=FakeClaude(Message("refusal", [])))._generate("write")
