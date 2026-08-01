"""Unit tests for scripts/judges/openai_api.py.

Only the pure response -> protocol transform is covered; the HTTP call needs a
funded API key. NOTE: unlike the Vertex judge, this wrapper has not been
exercised against a live completion - the key available during development had
no quota - so these tests are the only evidence its response handling is right.
"""

import importlib.util
import json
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
