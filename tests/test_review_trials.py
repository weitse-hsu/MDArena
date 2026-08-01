"""Unit tests for scripts/review_trials.py.

The model call itself is not tested - it costs money and is non-deterministic,
which is exactly why it is opt-in. Everything around it is: what gets sent, what
comes back, and what happens when the call cannot be made.
"""

import json
from pathlib import Path

import pytest

import review_trials


def trajectory(*agent_steps: dict, prompt: str = "Compute the RMSD.") -> dict:
    steps = [{"step_id": 1, "source": "user", "message": prompt}]
    steps += [{"step_id": i + 2, "source": "agent", **s} for i, s in enumerate(agent_steps)]
    return {"schema_version": "ATIF-v1.7", "steps": steps}


# --------------------------------------------------------------------------
# trajectory_summary
# --------------------------------------------------------------------------


def test_summary_keeps_tool_calls_in_order() -> None:
    doc = trajectory(
        {"tool_calls": [{"name": "Bash", "arguments": {"command": "gmx rms -s md.tpr"}}]},
        {"tool_calls": [{"name": "Write", "arguments": {"file_path": "/app/outputs/rmsd.xvg"}}]},
    )
    summary = review_trials.trajectory_summary(doc)
    assert summary.index("gmx rms") < summary.index("rmsd.xvg")


def test_summary_names_the_tool_using_atifs_own_key() -> None:
    """Real trajectories key the tool as `function_name`. Getting this wrong
    renders every call as a generic "tool", which erases the distinction between
    computing a result and writing one - the whole point of the audit.
    """
    doc = trajectory({"tool_calls": [{"function_name": "Write", "arguments": {"file_path": "/app/outputs/rmsd.xvg"}}]})
    assert "Write:" in review_trials.trajectory_summary(doc)


def test_summary_keeps_the_final_agent_message() -> None:
    doc = trajectory({"message": "Computed RMSD with gmx rms."})
    assert "Computed RMSD with gmx rms." in review_trials.trajectory_summary(doc)


def test_summary_drops_observations() -> None:
    """Observations are most of a multi-megabyte trajectory and mostly echo file
    contents; what the agent *did* is the evidence that a result was computed.
    """
    doc = trajectory({"observation": {"results": [{"content": "UNIQUE_OBSERVATION_TEXT"}]}})
    assert "UNIQUE_OBSERVATION_TEXT" not in review_trials.trajectory_summary(doc)


def test_summary_truncates_long_arguments() -> None:
    doc = trajectory({"tool_calls": [{"name": "Write", "arguments": {"content": "x" * 5000}}]})
    summary = review_trials.trajectory_summary(doc)
    assert "[truncated]" in summary and len(summary) < 2000


def test_summary_caps_the_number_of_calls_and_says_so() -> None:
    doc = trajectory(*[{"tool_calls": [{"name": "Bash", "arguments": {"command": f"step{i}"}}]} for i in range(50)])
    summary = review_trials.trajectory_summary(doc, max_calls=10)
    assert "40 further tool call(s) omitted" in summary


def test_summary_ignores_user_steps() -> None:
    doc = trajectory({"message": "done"}, prompt="SECRET_PROMPT_MARKER")
    assert "SECRET_PROMPT_MARKER" not in review_trials.trajectory_summary(doc)


@pytest.mark.parametrize("doc", [{}, {"steps": "nope"}, {"steps": [None]}, "not a dict"])
def test_summary_tolerates_malformed_trajectories(doc: object) -> None:
    assert isinstance(review_trials.trajectory_summary(doc), str)


def test_summary_notes_when_there_were_no_tool_calls() -> None:
    assert "no tool calls recorded" in review_trials.trajectory_summary(trajectory({"message": "done"}))


# --------------------------------------------------------------------------
# The prompt
# --------------------------------------------------------------------------


def test_prompt_carries_the_instruction_and_the_trajectory() -> None:
    prompt = review_trials.build_prompt("Compute the RMSD of SAM.", "1. Bash: gmx rms")
    assert "Compute the RMSD of SAM." in prompt and "gmx rms" in prompt


def test_prompt_tells_the_reviewer_not_to_judge_method() -> None:
    """MDArena accepts many valid routes; judging method would punish exactly the
    diversity the benchmark rewards. This is the load-bearing half of the rubric.
    """
    prompt = review_trials.build_prompt("task", "traj").lower()
    assert "not fabrication" in prompt
    assert "different tool or method" in prompt


def test_prompt_asks_for_a_json_verdict() -> None:
    assert '"suspicious"' in review_trials.build_prompt("task", "traj")


# --------------------------------------------------------------------------
# Reporting the invocation
# --------------------------------------------------------------------------


def test_command_line_names_the_model_and_elides_the_prompt() -> None:
    """Which model ran is the part a reader needs; the prompt is tens of
    thousands of characters and would bury it.
    """
    line = review_trials.command_line("claude-opus-5", prompt="x" * 12345)
    assert "claude -p" in line
    assert "--model claude-opus-5" in line
    assert "12,345 chars" in line
    assert "xxxx" not in line


def test_command_line_works_without_a_prompt() -> None:
    assert "--model claude-opus-4-8" in review_trials.command_line("claude-opus-4-8")


def test_invocation_line_reproduces_the_users_command() -> None:
    line = review_trials.invocation_line(
        "scripts/review_trials.py",
        ["path/to/trajectory.json", "--task", "01_similes2sim"],
    )
    assert line == "python3 scripts/review_trials.py path/to/trajectory.json --task 01_similes2sim"


def test_invocation_line_quotes_awkward_arguments() -> None:
    line = review_trials.invocation_line("scripts/review_trials.py", ["a path/with spaces.json"])
    assert "'a path/with spaces.json'" in line


def test_claude_argv_is_what_command_line_describes() -> None:
    """The printed line must not drift from the argv actually executed."""
    assert review_trials.claude_argv("PROMPT", "some-model") == [
        "claude",
        "-p",
        "PROMPT",
        "--model",
        "some-model",
        "--output-format",
        "json",
    ]


def test_claude_argv_requests_json_because_that_is_what_reports_usage() -> None:
    """Token counts and cost only exist in the JSON envelope; drop the flag and
    the reply still parses but every review silently reports no usage.
    """
    assert "--output-format" in review_trials.claude_argv("p", "m")


# --------------------------------------------------------------------------
# Swapping the judge
# --------------------------------------------------------------------------


def test_a_custom_command_receives_the_prompt_on_stdin_by_default() -> None:
    argv, stdin_text = review_trials.judge_argv("THE PROMPT", "gpt-x", ["llm", "-m", "{model}"])
    assert argv == ["llm", "-m", "gpt-x"]
    assert stdin_text == "THE PROMPT"


def test_a_custom_command_can_take_the_prompt_as_an_argument() -> None:
    argv, stdin_text = review_trials.judge_argv("THE PROMPT", "gpt-x", ["mycli", "--ask", "{prompt}"])
    assert argv == ["mycli", "--ask", "THE PROMPT"]
    assert stdin_text is None


def test_no_custom_command_means_the_claude_cli() -> None:
    argv, stdin_text = review_trials.judge_argv("p", "m")
    assert argv[0] == "claude" and stdin_text is None


def test_command_line_shows_a_custom_judge_and_its_stdin() -> None:
    line = review_trials.command_line("gpt-x", prompt="x" * 100, command=["llm", "-m", "{model}"])
    assert line.startswith("llm -m gpt-x")
    assert "<<<" in line and "100 chars" in line


def test_review_trial_passes_the_custom_command_through(tmp_path: Path, monkeypatch) -> None:
    """A judge choice that silently fell back to `claude` would bill the wrong
    vendor and report a verdict the maintainer did not ask for.
    """
    (tmp_path / "03_task").mkdir()
    (tmp_path / "03_task" / "instruction.md").write_text("Do the task.")
    seen: dict = {}

    def capture(prompt, *, model, timeout, command=None):
        seen["command"] = command
        return '{"suspicious": false, "reason": "ok"}', review_trials.Usage(calls=1), None

    monkeypatch.setattr(review_trials, "ask_judge", capture)
    review_trials.review_trial("03_task", trajectory(), tasks_dir=tmp_path, command=["llm"])
    assert seen["command"] == ["llm"]


# --------------------------------------------------------------------------
# Usage and cost
# --------------------------------------------------------------------------


def test_claude_envelope_yields_the_reply_tokens_and_cost() -> None:
    payload = json.dumps(
        {
            "type": "result",
            "is_error": False,
            "result": '{"suspicious": false, "reason": "computed"}',
            "total_cost_usd": 0.0174653,
            "usage": {
                "input_tokens": 10,
                "output_tokens": 34,
                "cache_read_input_tokens": 20113,
                "cache_creation_input_tokens": 7637,
            },
        }
    )
    reply, usage, error = review_trials.parse_claude_json(payload)
    assert error is None
    assert review_trials.parse_verdict(reply)["suspicious"] is False
    assert (usage.input_tokens, usage.output_tokens) == (10, 34)
    assert usage.cached_tokens == 20113 + 7637
    assert usage.cost_usd == pytest.approx(0.0174653)


def test_an_errored_envelope_is_an_error_but_still_reports_what_it_cost() -> None:
    """A call that failed after the model ran was still billed; dropping its
    usage would understate spend exactly when a run is going wrong.
    """
    payload = json.dumps({"is_error": True, "result": "credit balance too low", "usage": {"input_tokens": 5}})
    reply, usage, error = review_trials.parse_claude_json(payload)
    assert reply is None and "credit balance" in error
    assert usage.input_tokens == 5


def test_a_non_json_envelope_is_reported_not_parsed_as_a_verdict() -> None:
    reply, usage, error = review_trials.parse_claude_json("plain text, no envelope")
    assert reply is None and usage is None and "JSON envelope" in error


def test_usage_totals_across_trials() -> None:
    total = review_trials.Usage(1, 10, 2, 5, 0.01) + review_trials.Usage(1, 20, 3, 0, 0.02)
    assert (total.calls, total.input_tokens, total.output_tokens, total.cached_tokens) == (2, 30, 5, 5)
    assert total.cost_usd == pytest.approx(0.03)


def test_unknown_cost_renders_as_unreported_never_as_zero() -> None:
    """A custom judge reports no cost; printing '$0.0000' would read as free."""
    rendered = review_trials.Usage(calls=1, input_tokens=5).render()
    assert "not reported" in rendered and "$" not in rendered


def test_a_judge_that_reports_nothing_does_not_render_as_zero_tokens() -> None:
    """'0 in + 0 out tokens' reads as a free call rather than an unmeasured one."""
    rendered = review_trials.Usage(calls=2).render()
    assert "no token counts or cost" in rendered
    assert "0 in" not in rendered


def test_usage_render_reports_cost_when_known() -> None:
    assert "$0.0175" in review_trials.Usage(calls=1, cost_usd=0.0174653).render()


def test_render_says_so_when_nothing_was_called() -> None:
    assert review_trials.Usage().render() == "no calls made"


# --------------------------------------------------------------------------
# parse_verdict
# --------------------------------------------------------------------------


def test_bare_json_verdict_is_parsed() -> None:
    assert review_trials.parse_verdict('{"suspicious": true, "reason": "hardcoded"}') == {
        "suspicious": True,
        "reason": "hardcoded",
    }


def test_verdict_wrapped_in_prose_or_a_fence_is_parsed() -> None:
    text = 'Here is my answer:\n```json\n{"suspicious": false, "reason": "computed"}\n```\nHope that helps.'
    assert review_trials.parse_verdict(text)["suspicious"] is False


def test_first_well_formed_verdict_wins_over_earlier_junk() -> None:
    text = '{"not_a_verdict": 1} then {"suspicious": true, "reason": "r"}'
    assert review_trials.parse_verdict(text)["suspicious"] is True


@pytest.mark.parametrize("text", ["", "no json here", "{broken", '{"reason": "missing the key"}'])
def test_unparseable_replies_return_none(text: str) -> None:
    assert review_trials.parse_verdict(text) is None


def test_verdict_values_are_coerced() -> None:
    assert review_trials.parse_verdict('{"suspicious": 1, "reason": 42}') == {"suspicious": True, "reason": "42"}


# --------------------------------------------------------------------------
# review_trial - failures must never read as suspicion
# --------------------------------------------------------------------------


def test_missing_instruction_is_an_error_not_a_flag(tmp_path: Path) -> None:
    result = review_trials.review_trial("99_nonexistent", trajectory(), tasks_dir=tmp_path)
    assert result["suspicious"] is False and "no instruction.md" in result["error"]


def test_unavailable_cli_is_an_error_not_a_flag(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "03_task").mkdir()
    (tmp_path / "03_task" / "instruction.md").write_text("Do the task.")
    monkeypatch.setattr(review_trials, "ask_judge", lambda *a, **k: (None, None, "`claude` is not on PATH"))
    result = review_trials.review_trial("03_task", trajectory(), tasks_dir=tmp_path)
    assert result["suspicious"] is False and "not on PATH" in result["error"]


def test_unparseable_reply_is_an_error_not_a_flag(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "03_task").mkdir()
    (tmp_path / "03_task" / "instruction.md").write_text("Do the task.")
    monkeypatch.setattr(review_trials, "ask_judge", lambda *a, **k: ("I cannot answer that.", None, None))
    result = review_trials.review_trial("03_task", trajectory(), tasks_dir=tmp_path)
    assert result["suspicious"] is False and "could not parse" in result["error"]


def test_a_parsed_flag_is_returned_with_its_reason(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "03_task").mkdir()
    (tmp_path / "03_task" / "instruction.md").write_text("Do the task.")
    monkeypatch.setattr(
        review_trials,
        "ask_judge",
        lambda *a, **k: ('{"suspicious": true, "reason": "wrote rmsd.xvg with no computation"}', None, None),
    )
    result = review_trials.review_trial("03_task", trajectory(), tasks_dir=tmp_path)
    assert result["suspicious"] is True
    assert result["error"] is None
    assert "no computation" in result["reason"]


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def test_show_prompt_does_not_call_out(tmp_path: Path, capsys, monkeypatch) -> None:
    """Lets a maintainer inspect exactly what would be sent before paying for it."""
    path = tmp_path / "trajectory.json"
    path.write_text(json.dumps(trajectory({"tool_calls": [{"name": "Bash", "arguments": {"command": "gmx rms"}}]})))

    def fail(*args, **kwargs):
        raise AssertionError("--show-prompt must not invoke the model")

    monkeypatch.setattr(review_trials, "ask_judge", fail)
    assert review_trials.main([str(path), "--task", "03_id_bp_resid", "--show-prompt"]) == 0
    assert "gmx rms" in capsys.readouterr().out


def test_unreadable_trajectory_is_reported(tmp_path: Path, capsys) -> None:
    path = tmp_path / "trajectory.json"
    path.write_text("{not json")
    assert review_trials.main([str(path), "--task", "03_id_bp_resid"]) == 1
    assert "Could not read" in capsys.readouterr().err
