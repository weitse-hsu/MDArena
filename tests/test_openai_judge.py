"""Unit tests for scripts/judges/openai_api.py.

The HTTP call is stubbed; a real one needs a funded API key. NOTE: unlike the
Vertex judge, this wrapper has not been exercised against a live completion -
the key available during development had no quota - so these tests are the only
evidence its request and response handling is right.
"""

import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "judges" / "openai_api.py"
_spec = importlib.util.spec_from_file_location("openai_api", _PATH)
openai_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(openai_api)

VERDICT = '{"suspicious": false, "reason": "computed"}'


def response(content: str = VERDICT, usage: dict | None = None, **choice) -> dict:
    message = {"role": "assistant", "content": content}
    message.update(choice.pop("message", {}))
    return {"choices": [{"message": message, "finish_reason": "stop", **choice}], "usage": usage or {}}


# --------------------------------------------------------------------------
# The transform
# --------------------------------------------------------------------------


def test_a_verdict_passes_through_with_usage_attached() -> None:
    out = openai_api.to_protocol(response(usage={"prompt_tokens": 5506, "completion_tokens": 447}))
    assert out["suspicious"] is False
    assert out["usage"]["input_tokens"] == 5506
    assert out["usage"]["output_tokens"] == 447


def test_reasoning_tokens_are_not_double_counted() -> None:
    """OpenAI's `completion_tokens` already includes reasoning tokens; the
    details block is a breakdown, not an addition. Vertex is the other way
    round, which is exactly the trap this pins down.
    """
    payload = response(
        usage={
            "prompt_tokens": 100,
            "completion_tokens": 500,
            "completion_tokens_details": {"reasoning_tokens": 450},
        }
    )
    assert openai_api.to_protocol(payload)["usage"]["output_tokens"] == 500


def test_cached_prompt_tokens_are_reported() -> None:
    payload = response(usage={"prompt_tokens": 900, "prompt_tokens_details": {"cached_tokens": 768}})
    assert openai_api.to_protocol(payload)["usage"]["cached_tokens"] == 768


def test_missing_usage_is_not_fatal() -> None:
    assert openai_api.to_protocol(response())["usage"]["input_tokens"] == 0


def test_cost_is_deliberately_absent() -> None:
    """OpenAI reports no price, and a hardcoded table would go stale silently."""
    assert "cost_usd" not in openai_api.to_protocol(response())["usage"]


# --------------------------------------------------------------------------
# Failures must be legible, not silent
# --------------------------------------------------------------------------


def test_an_api_error_is_surfaced_with_its_message() -> None:
    payload = {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota"}}
    with pytest.raises(ValueError, match="exceeded your current quota"):
        openai_api.to_protocol(payload)


def test_a_refusal_is_reported_as_such_not_as_a_verdict() -> None:
    """A refusal must never be read as "not suspicious"."""
    payload = response(content="", message={"refusal": "I can't help with that."})
    with pytest.raises(ValueError, match="refused"):
        openai_api.to_protocol(payload)


def test_a_truncated_reply_names_its_finish_reason() -> None:
    payload = response(content="", finish_reason="length")
    with pytest.raises(ValueError, match="length"):
        openai_api.to_protocol(payload)


def test_text_that_is_not_a_verdict_is_an_error() -> None:
    with pytest.raises(ValueError, match="not a verdict"):
        openai_api.to_protocol(response(content='{"answer": 42}'))


def test_text_that_is_not_json_is_an_error() -> None:
    with pytest.raises(json.JSONDecodeError):
        openai_api.to_protocol(response(content="I would rather not say."))


def test_the_schema_is_strict_so_the_shape_is_guaranteed() -> None:
    """Without `strict`, json_schema is a hint the model may drift from - which
    is the failure that produced "could not parse a verdict" on paid calls.
    """
    schema = openai_api.RESPONSE_FORMAT["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False
    assert schema["schema"]["required"] == ["suspicious", "reason"]


# --------------------------------------------------------------------------
# main: the request it sends, and every way the call can fail
# --------------------------------------------------------------------------


class _Response:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        return None


@pytest.fixture
def openai(monkeypatch):
    """API key set, stdin set, and every outgoing request captured."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    sent: list = []
    state = {"reply": json.dumps(response(usage={"prompt_tokens": 7, "completion_tokens": 2})).encode()}

    def urlopen(request, timeout=None):
        sent.append((request, timeout))
        reply = state["reply"]
        if isinstance(reply, BaseException):
            raise reply
        return _Response(reply)

    monkeypatch.setattr(openai_api.urllib.request, "urlopen", urlopen)

    def run(argv: list[str], prompt: str = "judge this", reply=None):
        if reply is not None:
            state["reply"] = reply
        monkeypatch.setattr(openai_api.sys, "stdin", io.StringIO(prompt))
        return openai_api.main(argv)

    run.sent = sent
    return run


def test_main_sends_the_model_prompt_and_strict_schema(openai, capsys) -> None:
    assert openai(["gpt-x"], prompt="Is this fabricated?") == 0
    request, timeout = openai.sent[0]
    body = json.loads(request.data)
    assert body["model"] == "gpt-x"
    assert body["messages"] == [{"role": "user", "content": "Is this fabricated?"}]
    assert body["response_format"] == openai_api.RESPONSE_FORMAT
    assert request.full_url == openai_api.ENDPOINT
    assert request.get_header("Authorization") == "Bearer sk-test"
    assert timeout == openai_api.TIMEOUT_SEC

    out = json.loads(capsys.readouterr().out)
    assert out["suspicious"] is False
    assert out["usage"] == {"input_tokens": 7, "output_tokens": 2, "cached_tokens": 0}


def test_main_defaults_the_model_when_none_is_given(openai) -> None:
    assert openai([]) == 0
    assert json.loads(openai.sent[0][0].data)["model"] == openai_api.DEFAULT_MODEL


def test_a_missing_api_key_fails_before_any_call(openai, monkeypatch, capsys) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(SystemExit) as exc:
        openai([])
    assert exc.value.code == 1
    assert openai.sent == []
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_an_empty_prompt_fails_before_any_paid_call(openai, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        openai([], prompt="\n\t ")
    assert exc.value.code == 1
    assert openai.sent == []
    assert "no prompt" in capsys.readouterr().err


def test_an_http_error_reports_status_and_body(openai, capsys) -> None:
    """429 insufficient_quota is the failure met in development; its body is
    the only place that says it is billing rather than rate limiting.
    """
    error = urllib.error.HTTPError(
        openai_api.ENDPOINT, 429, "Too Many Requests", {}, io.BytesIO(b'{"error": {"code": "insufficient_quota"}}')
    )
    with pytest.raises(SystemExit) as exc:
        openai([], reply=error)
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "429" in captured.err and "insufficient_quota" in captured.err
    assert captured.out == "", "a failed call must never print something that parses as a verdict"


@pytest.mark.parametrize("error", [TimeoutError("timed out"), urllib.error.URLError("dns")])
def test_an_unreachable_endpoint_is_a_clean_failure(openai, capsys, error) -> None:
    with pytest.raises(SystemExit) as exc:
        openai([], reply=error)
    assert exc.value.code == 1
    assert "could not reach OpenAI" in capsys.readouterr().err


def test_a_non_json_body_is_a_clean_failure(openai, capsys) -> None:
    with pytest.raises(SystemExit):
        openai([], reply=b"<html>502 Bad Gateway</html>")
    assert "not JSON" in capsys.readouterr().err


@pytest.mark.parametrize(
    "payload",
    [
        response(content="I would rather not say."),
        response(content='{"answer": 42}'),
        response(content="", message={"refusal": "no"}),
        {"choices": []},
        {"error": {"message": "quota"}},
    ],
    ids=["prose", "wrong-shape", "refusal", "no-choices", "api-error"],
)
def test_an_unusable_reply_exits_nonzero_and_prints_no_verdict(openai, capsys, payload) -> None:
    """Protocol: a failed review exits non-zero with the reason on stderr. A
    reply that silently became `{"suspicious": false}` would clear the trial.
    """
    with pytest.raises(SystemExit) as exc:
        openai([], reply=json.dumps(payload).encode())
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("openai_api: ")
