"""Unit tests for scripts/judges/gemini_vertex.py.

The HTTP call and gcloud are stubbed - a real call needs credentials and costs
money, which is why it is a wrapper script rather than part of the checker.
Loaded by path because `scripts/judges/` is a directory of executables, not an
importable package.
"""

import importlib.util
import io
import json
import urllib.error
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


# --------------------------------------------------------------------------
# Credentials: every gcloud failure is a clean exit 1 with a reason
#
# A judge that crashes with a traceback, or prints nothing and exits 0, is read
# by review_trials.py as an unparseable verdict rather than as "the judge could
# not run" - and the protocol says a failed review must exit non-zero with the
# reason on stderr.
# --------------------------------------------------------------------------


class _Proc:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _raise(exc: BaseException):
    def run(*_a, **_k):
        raise exc

    return run


def test_missing_gcloud_is_named_rather_than_a_traceback(monkeypatch, capsys) -> None:
    monkeypatch.setattr(gemini_vertex.subprocess, "run", _raise(FileNotFoundError("gcloud")))
    with pytest.raises(SystemExit) as exc:
        gemini_vertex.access_token()
    assert exc.value.code == 1
    assert "not on PATH" in capsys.readouterr().err


def test_a_hung_gcloud_is_reported_as_a_token_failure(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        gemini_vertex.subprocess, "run", _raise(gemini_vertex.subprocess.TimeoutExpired(cmd="gcloud", timeout=60))
    )
    with pytest.raises(SystemExit):
        gemini_vertex.access_token()
    assert "could not get an access token" in capsys.readouterr().err


def test_gcloud_auth_failure_forwards_its_own_stderr(monkeypatch, capsys) -> None:
    """The usual cause is an expired login; gcloud's own message says how to fix it."""
    monkeypatch.setattr(
        gemini_vertex.subprocess, "run", lambda *a, **k: _Proc(1, stderr="ERROR: Reauthentication required.\n")
    )
    with pytest.raises(SystemExit):
        gemini_vertex.access_token()
    assert "Reauthentication required" in capsys.readouterr().err


def test_gcloud_failure_with_no_stderr_still_says_something(monkeypatch, capsys) -> None:
    monkeypatch.setattr(gemini_vertex.subprocess, "run", lambda *a, **k: _Proc(1))
    with pytest.raises(SystemExit):
        gemini_vertex.access_token()
    assert "could not print an access token" in capsys.readouterr().err


def test_access_token_is_stripped_of_its_trailing_newline(monkeypatch) -> None:
    """A newline left in the token would end up inside the Authorization header."""
    monkeypatch.setattr(gemini_vertex.subprocess, "run", lambda *a, **k: _Proc(0, stdout="ya29.token\n"))
    assert gemini_vertex.access_token() == "ya29.token"


def test_an_explicit_project_skips_gcloud_entirely(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_VERTEX_PROJECT", "my-proj")
    monkeypatch.setattr(gemini_vertex.subprocess, "run", _raise(AssertionError("gcloud should not be asked")))
    assert gemini_vertex.project_id() == "my-proj"


def test_project_falls_back_to_the_gcloud_default(monkeypatch) -> None:
    monkeypatch.delenv("GOOGLE_VERTEX_PROJECT", raising=False)
    monkeypatch.setattr(gemini_vertex.subprocess, "run", lambda *a, **k: _Proc(0, stdout="bench-proj\n"))
    assert gemini_vertex.project_id() == "bench-proj"


@pytest.mark.parametrize("stdout", ["", "(unset)\n"])
def test_an_unconfigured_gcloud_project_is_an_error_not_a_bad_url(monkeypatch, capsys, stdout: str) -> None:
    """`gcloud config get-value project` prints `(unset)` rather than failing;
    taken literally that builds a URL for a project called "(unset)".
    """
    monkeypatch.delenv("GOOGLE_VERTEX_PROJECT", raising=False)
    monkeypatch.setattr(gemini_vertex.subprocess, "run", lambda *a, **k: _Proc(0, stdout=stdout))
    with pytest.raises(SystemExit):
        gemini_vertex.project_id()
    assert "GOOGLE_VERTEX_PROJECT" in capsys.readouterr().err


def test_project_lookup_without_gcloud_points_at_the_env_var(monkeypatch, capsys) -> None:
    monkeypatch.delenv("GOOGLE_VERTEX_PROJECT", raising=False)
    monkeypatch.setattr(gemini_vertex.subprocess, "run", _raise(FileNotFoundError("gcloud")))
    with pytest.raises(SystemExit):
        gemini_vertex.project_id()
    assert "GOOGLE_VERTEX_PROJECT" in capsys.readouterr().err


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
def vertex(monkeypatch):
    """Credentials stubbed, stdin set, and every outgoing request captured."""
    monkeypatch.setattr(gemini_vertex, "access_token", lambda: "tok")
    monkeypatch.setenv("GOOGLE_VERTEX_PROJECT", "proj")
    monkeypatch.delenv("GOOGLE_VERTEX_LOCATION", raising=False)
    sent: list = []
    state = {"reply": json.dumps(response(VERDICT, promptTokenCount=3)).encode()}

    def urlopen(request, timeout=None):
        sent.append((request, timeout))
        reply = state["reply"]
        if isinstance(reply, BaseException):
            raise reply
        return _Response(reply)

    monkeypatch.setattr(gemini_vertex.urllib.request, "urlopen", urlopen)

    def run(argv: list[str], prompt: str = "judge this", reply=None):
        if reply is not None:
            state["reply"] = reply
        monkeypatch.setattr(gemini_vertex.sys, "stdin", io.StringIO(prompt))
        return gemini_vertex.main(argv)

    run.sent = sent
    return run


def test_main_sends_the_prompt_with_the_verdict_schema_attached(vertex, capsys) -> None:
    """The schema on the request is what makes the verdict's shape guaranteed
    rather than requested - dropping it reintroduces unparseable verdicts.
    """
    assert vertex(["gemini-x"], prompt="Is this fabricated?") == 0
    request, timeout = vertex.sent[0]
    body = json.loads(request.data)
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Is this fabricated?"}]}]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["responseSchema"] == gemini_vertex.VERDICT_SCHEMA
    assert request.get_header("Authorization") == "Bearer tok"
    assert request.full_url == gemini_vertex.endpoint("proj", "global", "gemini-x")
    assert timeout == gemini_vertex.TIMEOUT_SEC

    out = json.loads(capsys.readouterr().out)
    assert out["suspicious"] is False
    assert out["usage"]["input_tokens"] == 3


def test_main_uses_the_default_model_and_honours_the_location_env(vertex, monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_VERTEX_LOCATION", "europe-west4")
    assert vertex([]) == 0
    request, _ = vertex.sent[0]
    assert request.full_url == gemini_vertex.endpoint("proj", "europe-west4", gemini_vertex.DEFAULT_MODEL)


def test_an_empty_prompt_fails_before_any_paid_call(vertex, capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        vertex([], prompt="  \n")
    assert exc.value.code == 1
    assert vertex.sent == []
    assert "no prompt" in capsys.readouterr().err


def test_an_http_error_reports_status_and_body(vertex, capsys) -> None:
    error = urllib.error.HTTPError(
        "https://x", 429, "Too Many Requests", {}, io.BytesIO(b'{"error": "RESOURCE_EXHAUSTED"}')
    )
    with pytest.raises(SystemExit) as exc:
        vertex([], reply=error)
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "429" in captured.err and "RESOURCE_EXHAUSTED" in captured.err
    assert captured.out == "", "a failed call must never print something that parses as a verdict"


@pytest.mark.parametrize("error", [TimeoutError("timed out"), urllib.error.URLError("dns")])
def test_an_unreachable_endpoint_is_a_clean_failure(vertex, capsys, error) -> None:
    with pytest.raises(SystemExit) as exc:
        vertex([], reply=error)
    assert exc.value.code == 1
    assert "could not reach Vertex" in capsys.readouterr().err


def test_a_non_json_body_is_a_clean_failure(vertex, capsys) -> None:
    with pytest.raises(SystemExit):
        vertex([], reply=b"<html>502 Bad Gateway</html>")
    assert "not JSON" in capsys.readouterr().err


@pytest.mark.parametrize(
    "payload",
    [
        {"candidates": [{"content": {"parts": [{"text": "not json at all"}]}}]},
        {"candidates": [{"content": {"parts": [{"text": '{"answer": 1}'}]}}]},
        {"candidates": [{"content": {"parts": []}}]},
        {"error": {"message": "quota"}},
    ],
    ids=["prose", "wrong-shape", "empty", "api-error"],
)
def test_an_unusable_reply_exits_nonzero_and_prints_no_verdict(vertex, capsys, payload) -> None:
    """Protocol: a failed review exits non-zero with the reason on stderr. A
    reply that silently became `{"suspicious": false}` would clear the trial.
    """
    with pytest.raises(SystemExit) as exc:
        vertex([], reply=json.dumps(payload).encode())
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("gemini_vertex: ")
