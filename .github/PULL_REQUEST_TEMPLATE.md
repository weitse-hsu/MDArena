## Description

Briefly describe what this PR adds or changes.

### Type of Change

- [ ] Bug fix
- [ ] New feature
- [ ] New Harbor-style benchmark task
- [ ] Improvement to an existing task
- [ ] Verifier or test update
- [ ] Documentation update
- [ ] Other

## Checklist

- [ ] I have read the [contributing guidelines](../CONTRIBUTING.md).
- [ ] New or changed tasks live under `tasks/<task_id>/`.
- [ ] The task has `task.toml`, `instruction.md`, `environment/Dockerfile`, and `tests/test.sh`.
- [ ] The verifier writes `/logs/verifier/reward.json`.
- [ ] Required agent outputs are declared in `task.toml` and requested in `instruction.md`.
- [ ] Large trajectory/run-input files are minimized (subsampled frames, stripped waters); anything undistributable is declared in `scripts/external_inputs.toml`.
- [ ] My code passes linting checks (`ruff check .`).
- [ ] My task(s) pass `python scripts/validate_tasks.py`.
