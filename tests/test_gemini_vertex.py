"""Unit tests for scripts/judges/gemini_vertex.py.

Only the pure response -> protocol transform is covered; the HTTP call needs
credentials and costs money, which is why it is a wrapper script rather than
part of the checker. Loaded by path because `scripts/judges/` is a directory of
executables, not an importable package.
"""

import importlib.util
import json
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "judges" / "gemini_vertex.py"
_spec = importlib.util.spec_from_file_location("gemini_vertex", _PATH)
gemini_vertex = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gemini_vertex)


def response(text: str, **usage) -> dict:
    return {
        "candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}],
        "usageMetadata": usage,
    }


VERDICT = '{"suspicious": false, "reason": "computed"}'


# --------------------------------------------------------------------------
# The transform
# --------------------------------------------------------------------------


def test_a_verdict_passes_through_with_usage_attached() -> None:
    out = gemini_vertex.to_protocol(response(VERDICT, promptTokenCount=81, candidatesTokenCount=24))
    assert out["suspicious"] is False
    assert out["reason"] == "computed"
    assert out["usage"]["input_tokens"] == 81


def test_thinking_tokens_count_as_output() -> None:
    """Thinking is generated and billed as output. Reporting only the visible
    tokens understated a measured call by more than tenfold - 24 against 293.
    """
    out = gemini_vertex.to_protocol(response(VERDICT, candidatesTokenCount=24, thoughtsTokenCount=293))
    assert out["usage"]["output_tokens"] == 317


def test_missing_usage_metadata_is_not_fatal() -> None:
    """A verdict with no usage is still a usable verdict."""
    out = gemini_vertex.to_protocol({"candidates": [{"content": {"parts": [{"text": VERDICT}]}}]})
    assert out["usage"]["input_tokens"] == 0


def test_parts_without_text_are_skipped() -> None:
    """Vertex returns a `thoughtSignature` part alongside the text one."""
    payload = {
        "candidates": [{"content": {"parts": [{"thoughtSignature": "AY89a1..."}, {"text": VERDICT}]}}],
        "usageMetadata": {},
    }
    assert gemini_vertex.to_protocol(payload)["suspicious"] is False


def test_cost_is_deliberately_absent() -> None:
    """Vertex reports no price, and a hardcoded table would go stale silently -
    so tokens are reported and cost is left to say "not reported".
    """
    out = gemini_vertex.to_protocol(response(VERDICT, promptTokenCount=10))
    assert "cost_usd" not in out["usage"]


# --------------------------------------------------------------------------
# Failures must be legible, not silent
# --------------------------------------------------------------------------


def test_an_api_error_is_surfaced_with_its_message() -> None:
    payload = {"error": {"code": 404, "message": "Publisher model `gemini-9` was not found"}}
    with pytest.raises(ValueError, match="was not found"):
        gemini_vertex.to_protocol(payload)


def test_an_empty_candidate_list_is_an_error() -> None:
    with pytest.raises(ValueError, match="no candidates"):
        gemini_vertex.to_protocol({"candidates": []})


def test_text_that_is_not_a_verdict_is_an_error() -> None:
    with pytest.raises(ValueError, match="not a verdict"):
        gemini_vertex.to_protocol(response('{"answer": 42}'))


def test_text_that_is_not_json_is_an_error() -> None:
    with pytest.raises(json.JSONDecodeError):
        gemini_vertex.to_protocol(response("I would rather not say."))


# --------------------------------------------------------------------------
# Endpoint construction
# --------------------------------------------------------------------------


def test_global_location_uses_the_unprefixed_host() -> None:
    url = gemini_vertex.endpoint("proj", "global", "gemini-3.5-flash")
    assert url.startswith("https://aiplatform.googleapis.com/")
    assert "/locations/global/" in url


def test_a_regional_location_prefixes_the_host() -> None:
    url = gemini_vertex.endpoint("proj", "us-central1", "gemini-3.5-flash")
    assert url.startswith("https://us-central1-aiplatform.googleapis.com/")


def test_the_schema_uses_vertexs_upper_case_type_names() -> None:
    """Vertex takes the OpenAPI subset and rejects lower-case type names rather
    than coercing them.
    """
    assert gemini_vertex.VERDICT_SCHEMA["type"] == "OBJECT"
    assert gemini_vertex.VERDICT_SCHEMA["properties"]["suspicious"]["type"] == "BOOLEAN"
