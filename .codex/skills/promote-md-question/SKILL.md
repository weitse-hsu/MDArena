---
name: promote-md-question
description: Use when promoting MD Agent Benchmark questions from benchmark/tmp_questions into benchmark/questions, inspecting and mechanically cleaning ques.yaml, checking input placement, and drafting eval.yaml skeletons without running validation.
---

# Promote MD Benchmark Question

Use this skill when the user wants to move a draft question from
`benchmark/tmp_questions/` into `benchmark/questions/` and prepare it for manual
review.

## Required Context

Before changing files, read the repo root `CONTEXT.md` if it exists. Use it for
the current benchmark/MDCircus contract.

## Workflow

1. Inspect `git status --short`.
2. Identify the draft question folder under `benchmark/tmp_questions/`.
3. Choose the target question id and folder under `benchmark/questions/`.
4. Run the repo-local helper in dry-run mode first:

```bash
python3 .codex/skills/promote-md-question/scripts/promote_question.py SOURCE --target-id TARGET_ID
```

5. Report the dry-run plan and any TODOs that need human/scientific judgment.
6. If the requested operation is clear, run with `--apply` and an eval template:

```bash
python3 .codex/skills/promote-md-question/scripts/promote_question.py SOURCE --target-id TARGET_ID --eval-template auto --apply
```

7. Read the promoted `ques.yaml` and newly drafted `eval.yaml`.
8. Make only safe mechanical edits unless the user gives scientific criteria.
9. Do not run `scripts/validate_question_evals.py`; there is no validation step
   for this workflow.
10. Finish with changed files and unresolved TODOs.

## Safe Mechanical Fixes

Allowed without asking:

- Change `id` to match the promoted target id.
- Convert deliverable paths beginning with `agent_outputs/` to `outputs/`.
- Rename local `expected_output/` to `expected_outputs/` if present.
- Create missing local `expected_outputs/` for eval skeleton references.
- Check whether each input `source_path` exists and whether it is file or dir.
- Flag missing, absolute, or outside-repo input paths.
- Generate an `eval.yaml` skeleton with TODO comments.

Do not silently decide scientific criteria: atom selections, cutoffs, tolerances,
reference values, expected residues, acceptable wording, protonation states, or
whether a task should refuse to act. Leave TODOs or ask the user.

## Input Placement Rule

Default: inputs should live in the question folder.

Exception: trajectory-analysis or otherwise huge MD data may stay under
`benchmark/data/`; `source_path` can point there relatively from the question
folder.

Read `references/question-guidelines.md` when deciding how to report placement
issues. Read `references/eval-patterns.md` before hand-editing an eval skeleton.
