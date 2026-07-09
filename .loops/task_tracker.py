#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOOPS = ROOT / ".loops"
BATCH_DIR = LOOPS / "task_batches"
PROTO_DIR = LOOPS / "proto-tasks"
ARCHIVE_DIR = LOOPS / "archive"
TASK_ID_CONF = LOOPS / "task_id_conf.md"
TRACKER = LOOPS / "task_tracker.csv"
DUPLICATES = LOOPS / "task_duplicates.csv"
TASKS_DIR = ROOT / "tasks"
CODEX = os.environ.get("CODEX_BIN", "codex")

FIELDS = [
    "task_id",
    "source_batch",
    "source_row",
    "gathering",
    "preparation",
    "solution",
    "created_at",
    "updated_at",
]
DUPLICATE_FIELDS = [
    "source_batch",
    "source_row",
    "duplicate_of",
    "reason",
    "created_at",
]
STAGES = ("gathering", "preparation", "solution")
RESET_STAGE_FILES = {
    "preparation": ("instruction.md", "task.toml", "environment", "preparation.md"),
    "solution": ("solution", "solution.md", ".codex_solution.json"),
}
STATUSES = {"", "run", "ok", "wait", "fail", "redo"}
STATUS_LABELS = {
    "": "pending",
    "run": "running",
    "ok": "ok",
    "wait": "waiting",
    "fail": "failed",
    "redo": "redo",
}
STATUS_COLORS = {
    "": "\033[2m",
    "run": "\033[33m",
    "ok": "\033[32m",
    "wait": "\033[36m",
    "fail": "\033[31m",
    "redo": "\033[35m",
}
RESET_COLOR = "\033[0m"
ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def log(message: str) -> None:
    print(f"[{now_iso()}] {message}", file=sys.stderr, flush=True)


def should_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    return sys.stdout.isatty()


def visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def pad_cell(text: str, width: int) -> str:
    return text + " " * max(0, width - visible_len(text))


def status_cell(status: str, color: bool) -> str:
    label = STATUS_LABELS[status]
    if not color:
        return label
    return f"{STATUS_COLORS[status]}{label}{RESET_COLOR}"


def format_table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [
        max(visible_len(headers[index]), *(visible_len(row[index]) for row in rows))
        for index in range(len(headers))
    ]
    rule = "+-" + "-+-".join("-" * width for width in widths) + "-+"
    lines = [
        rule,
        "| "
        + " | ".join(pad_cell(header, width) for header, width in zip(headers, widths))
        + " |",
        rule,
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(pad_cell(cell, width) for cell, width in zip(row, widths))
            + " |"
        )
    lines.append(rule)
    return "\n".join(lines)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def field_named(fieldnames: list[str], name: str) -> str | None:
    name = name.lower()
    for field in fieldnames:
        if field.strip().lower() == name:
            return field
    return None


def csv_files() -> list[Path]:
    if not BATCH_DIR.exists():
        return []
    return sorted(
        path
        for path in BATCH_DIR.glob("*.csv")
        if path.is_file() and not path.name.startswith(".")
    )


def empty_batch_row(row: dict[str, str]) -> bool:
    return all(not str(value).strip() for key, value in row.items() if key)


def read_batch(path: Path) -> list[tuple[str, dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        id_field = field_named(fieldnames, "id")
        rows = []
        for index, row in enumerate(reader, start=1):
            clean = {str(key or ""): value or "" for key, value in row.items()}
            if empty_batch_row(clean):
                continue
            id_value = clean.get(id_field, "") if id_field else ""
            source_row = id_value.strip() or str(index)
            rows.append((source_row, clean))
    seen: set[str] = set()
    for source_row, _ in rows:
        if source_row in seen:
            raise SystemExit(f"duplicate source_row {source_row!r} in {path.name}")
        seen.add(source_row)
    return rows


def load_tracker() -> list[dict[str, str]]:
    if not TRACKER.exists():
        return []
    with TRACKER.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
        rows = [
            {field: row.get(field, "") for field in FIELDS}
            for row in csv.DictReader(handle)
        ]
    validate_tracker(rows)
    return rows


def save_tracker(rows: list[dict[str, str]]) -> None:
    LOOPS.mkdir(exist_ok=True)
    with TRACKER.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def load_duplicates() -> list[dict[str, str]]:
    if not DUPLICATES.exists():
        return []
    with DUPLICATES.open(newline="", encoding="utf-8-sig", errors="replace") as handle:
        rows = [
            {field: row.get(field, "") for field in DUPLICATE_FIELDS}
            for row in csv.DictReader(handle)
        ]
    return rows


def save_duplicates(rows: list[dict[str, str]]) -> None:
    LOOPS.mkdir(exist_ok=True)
    with DUPLICATES.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=DUPLICATE_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def validate_tracker(rows: list[dict[str, str]]) -> None:
    task_ids: set[str] = set()
    source_keys: set[tuple[str, str]] = set()
    for row in rows:
        task_id = row.get("task_id", "")
        source_key = (row.get("source_batch", ""), row.get("source_row", ""))
        if task_id in task_ids:
            raise SystemExit(f"duplicate task_id in tracker: {task_id}")
        if source_key in source_keys:
            raise SystemExit(f"duplicate source row in tracker: {source_key}")
        task_ids.add(task_id)
        source_keys.add(source_key)
        for stage in STAGES:
            if row.get(stage, "") not in allowed_statuses(stage):
                raise SystemExit(
                    f"invalid {stage} status for {task_id}: {row.get(stage)!r}"
                )


def repo_number(repo_id: str) -> int | None:
    match = re.match(r"^(\d+)_", repo_id)
    return int(match.group(1)) if match else None


def next_task_number(rows: list[dict[str, str]]) -> int:
    numbers = [
        number for row in rows if (number := repo_number(row.get("task_id", "")))
    ]
    if TASKS_DIR.exists():
        numbers.extend(
            number
            for path in TASKS_DIR.iterdir()
            for number in [repo_number(path.name)]
            if number is not None
        )
    return max(numbers, default=0) + 1


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"^slug\s*:\s*", "", text)
    text = re.sub(r"`+", "", text)
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:60].strip("_") or "task"


def fallback_slug(row: dict[str, str]) -> str:
    for wanted in ("task description", "task", "target system", "name"):
        for key, value in row.items():
            if value and wanted in key.strip().lower():
                return slugify(value)
    return "task"


def task_id_rules() -> str:
    if not TASK_ID_CONF.exists():
        return ""
    return TASK_ID_CONF.read_text(encoding="utf-8", errors="replace").strip()


def row_json(row: dict[str, str]) -> str:
    return json.dumps(row, indent=2, ensure_ascii=False)


def run_codex(
    prompt: str, output_file: Path, step: str
) -> subprocess.CompletedProcess[str]:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        CODEX,
        "exec",
        "-C",
        str(ROOT),
        "-s",
        "workspace-write",
        "-c",
        'sandbox_permissions=["disk-full-read-access"]',
        "--color",
        "never",
        "--output-last-message",
        str(output_file),
        "-",
    ]
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=ROOT,
    )
    output: dict[str, str] = {}

    def wait_for_codex() -> None:
        output["stdout"], output["stderr"] = process.communicate(prompt)

    thread = threading.Thread(target=wait_for_codex, daemon=True)
    thread.start()
    dots = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
    index = 0
    width = 0
    try:
        while thread.is_alive():
            line = f"[{now_iso()}] {dots[index % len(dots)]} {step}"
            print(
                f"\r{line}{' ' * max(0, width - len(line))}",
                end="",
                file=sys.stderr,
                flush=True,
            )
            width = len(line)
            index += 1
            thread.join(0.2)
    except KeyboardInterrupt:
        process.terminate()
        raise
    status = "done" if process.returncode == 0 else f"failed ({process.returncode})"
    line = f"[{now_iso()}] {step}: {status}"
    print(f"\r{line}{' ' * max(0, width - len(line))}", file=sys.stderr, flush=True)
    return subprocess.CompletedProcess(
        cmd, process.returncode, output.get("stdout", ""), output.get("stderr", "")
    )


def propose_slug(row: dict[str, str], source_label: str) -> str:
    tmp = LOOPS / ".tracker_slug.txt"
    tmp.unlink(missing_ok=True)
    prompt = f"""Suggest a short slug-only task id for a prototype MD benchmark task.

Return only the slug phrase. Do not include a numeric prefix. Follow these task
id rules if relevant:

{task_id_rules() or "(no extra rules)"}

CSV row:
{row_json(row)}
"""
    result = run_codex(
        prompt, tmp, f"{source_label}: running codex to choose proto-task slug"
    )
    text = (
        tmp.read_text(encoding="utf-8", errors="replace").strip()
        if tmp.exists()
        else ""
    )
    tmp.unlink(missing_ok=True)
    if result.returncode == 0 and text:
        return slugify(text)
    log(f"slug proposal failed; using fallback slug\n{result.stderr}")
    return fallback_slug(row)


def duplicate_from_text(text: str) -> tuple[bool | None, str, str]:
    duplicate: bool | None = None
    duplicate_of = ""
    reason = ""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "duplicate":
            if value.lower() == "yes":
                duplicate = True
            elif value.lower() == "no":
                duplicate = False
        elif key == "duplicate_of":
            duplicate_of = value
        elif key == "reason":
            reason = value
    return duplicate, duplicate_of, reason


def duplicate_task(row: dict[str, str], source_label: str) -> tuple[bool, str, str]:
    tmp = LOOPS / ".duplicate_check.txt"
    tmp.unlink(missing_ok=True)
    prompt = f"""Check whether this candidate MD benchmark task is already present.

Inspect only these repo locations:
- tasks/
- .loops/proto-tasks/

Decide whether the candidate is the same task as an existing production task or
proto-task. Match on the scientific/benchmark task, not just wording. Do not edit
files.

Return exactly this format:
duplicate: yes
duplicate_of: tasks/<existing task id> or .loops/proto-tasks/<existing proto-task id>
reason: one short sentence

or:
duplicate: no
duplicate_of:
reason: one short sentence

CSV row:
{row_json(row)}
"""
    result = run_codex(prompt, tmp, f"{source_label}: running codex duplicate check")
    text = tmp.read_text(encoding="utf-8", errors="replace").strip() if tmp.exists() else ""
    tmp.unlink(missing_ok=True)
    if result.returncode != 0:
        log(f"duplicate check failed; importing candidate anyway\n{result.stderr}")
        return False, "", "duplicate check failed"
    duplicate, duplicate_of, reason = duplicate_from_text(text)
    if duplicate is None:
        log(f"duplicate check returned unclear result; importing candidate anyway\n{text}")
        return False, "", "duplicate check unclear"
    return duplicate, duplicate_of, reason or "no reason provided"


def record_duplicate(
    duplicates: list[dict[str, str]],
    source_batch: str,
    source_row: str,
    duplicate_of: str,
    reason: str,
) -> None:
    duplicates.append(
        {
            "source_batch": source_batch,
            "source_row": source_row,
            "duplicate_of": duplicate_of,
            "reason": reason,
            "created_at": now_iso(),
        }
    )
    save_duplicates(duplicates)


def alpha_suffix(number: int) -> str:
    letters = ""
    while number > 0:
        number -= 1
        letters = chr(ord("a") + number % 26) + letters
        number //= 26
    return letters or "a"


def unique_task_id(slug: str, rows: list[dict[str, str]]) -> str:
    base = slugify(slug)
    used = {row.get("task_id", "") for row in rows}
    task_id = base
    variant = 0
    while (
        task_id in used
        or (PROTO_DIR / task_id).exists()
        or (TASKS_DIR / task_id).exists()
    ):
        variant += 1
        suffix = "variant" if variant == 1 else f"variant_{alpha_suffix(variant - 1)}"
        task_id = f"{base}_{suffix}"
    return task_id


def import_batch_row(
    rows: list[dict[str, str]],
    batch_name: str,
    source_row: str,
    batch_row: dict[str, str],
    source_label: str,
) -> str:
    task_id = unique_task_id(propose_slug(batch_row, source_label), rows)
    timestamp = now_iso()
    rows.append(
        {
            "task_id": task_id,
            "source_batch": batch_name,
            "source_row": source_row,
            "gathering": "",
            "preparation": "",
            "solution": "",
            "created_at": timestamp,
            "updated_at": timestamp,
        }
    )
    (PROTO_DIR / task_id).mkdir(parents=True, exist_ok=True)
    save_tracker(rows)
    return task_id


def import_batches() -> int:
    LOOPS.mkdir(exist_ok=True)
    PROTO_DIR.mkdir(parents=True, exist_ok=True)
    rows = load_tracker()
    duplicates = load_duplicates()
    existing = {(row["source_batch"], row["source_row"]) for row in rows}
    duplicate_sources = {
        (row["source_batch"], row["source_row"]) for row in duplicates
    }
    added = 0
    for batch in csv_files():
        for source_row, batch_row in read_batch(batch):
            source_key = (batch.name, source_row)
            if source_key in existing or source_key in duplicate_sources:
                continue
            source_label = f"{batch.name} source row {source_row}"
            duplicate, duplicate_of, reason = duplicate_task(batch_row, source_label)
            if duplicate:
                record_duplicate(
                    duplicates, batch.name, source_row, duplicate_of, reason
                )
                duplicate_sources.add(source_key)
                match = f" ({duplicate_of})" if duplicate_of else ""
                log(
                    f"recorded duplicate candidate from {source_label}{match}: {reason}"
                )
                continue
            task_id = import_batch_row(
                rows, batch.name, source_row, batch_row, source_label
            )
            existing.add(source_key)
            added += 1
            log(f"imported {task_id} from {batch.name} source row {source_row}")
    if added == 0:
        log("no new batch rows to import")
    return added


def allowed_statuses(stage: str) -> set[str]:
    if stage == "gathering":
        return STATUSES
    if stage in {"preparation", "solution"}:
        return STATUSES - {"redo"}
    raise SystemExit(f"unknown stage: {stage}")


def ready(row: dict[str, str], stage: str) -> bool:
    if stage == "gathering":
        return row["gathering"] == "" or (
            row["gathering"] == "redo"
            and row["preparation"] == ""
            and row["solution"] == ""
        )
    if stage == "preparation":
        return row["gathering"] == "ok" and row["preparation"] == ""
    if stage == "solution":
        return row["preparation"] == "ok" and row["solution"] == ""
    raise SystemExit(f"unknown stage: {stage}")


def batch_row(source_batch: str, source_row: str) -> dict[str, str]:
    path = BATCH_DIR / source_batch
    for candidate_source_row, row in read_batch(path):
        if candidate_source_row == source_row:
            return row
    raise SystemExit(f"could not find source row {source_row!r} in {source_batch}")


def claim(stage: str) -> None:
    if stage not in STAGES:
        raise SystemExit(f"stage must be one of: {', '.join(STAGES)}")
    rows = load_tracker()
    for row in rows:
        if not ready(row, stage):
            continue
        source = batch_row(row["source_batch"], row["source_row"])
        row[stage] = "run"
        row["updated_at"] = now_iso()
        proto_dir = PROTO_DIR / row["task_id"]
        proto_dir.mkdir(parents=True, exist_ok=True)
        save_tracker(rows)
        print(
            json.dumps(
                {
                    "task_id": row["task_id"],
                    "proto_dir": rel(proto_dir),
                    "row": source,
                },
                ensure_ascii=False,
            )
        )
        return
    print("{}")


def status_from_text(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.lower().startswith("status:"):
            return None
        status = stripped.split(":", 1)[1].strip().lower()
        return status if status in STATUSES and status else None
    return None


def refresh() -> int:
    rows = load_tracker()
    changed = 0
    for row in rows:
        for stage in STAGES:
            stage_file = PROTO_DIR / row["task_id"] / f"{stage}.md"
            if not stage_file.exists():
                continue
            status = status_from_text(
                stage_file.read_text(encoding="utf-8", errors="replace")
            )
            if status is None or status not in allowed_statuses(stage):
                log(
                    f"{rel(stage_file)} has missing or invalid status; leaving tracker unchanged"
                )
                continue
            if row[stage] != status:
                row[stage] = status
                row["updated_at"] = now_iso()
                changed += 1
    if changed:
        save_tracker(rows)
    log(f"refreshed {changed} status cell(s)")
    return changed


def tracker_table() -> str:
    rows = load_tracker()
    if not rows:
        return "No tasks tracked."
    color = should_color()
    table_rows = [
        [
            row["task_id"],
            f"{row['source_batch']}:{row['source_row']}",
            status_cell(row["gathering"], color),
            status_cell(row["preparation"], color),
            status_cell(row["solution"], color),
        ]
        for row in rows
    ]
    return format_table(
        ["Task ID", "Source", "Gathering", "Preparation", "Solution"], table_rows
    )


def list_tracker() -> None:
    print(tracker_table())


def parse_watch_interval(value: str | None) -> float:
    if value is None:
        return 2.0
    try:
        interval = float(value)
    except ValueError:
        raise SystemExit("watch interval must be a number of seconds") from None
    if interval <= 0:
        raise SystemExit("watch interval must be greater than 0")
    return interval


def watch_tracker(interval: float = 2.0) -> None:
    if not sys.stdout.isatty():
        raise SystemExit("list --watch requires an interactive terminal")
    try:
        while True:
            print("\033[2J\033[H", end="")
            print(f"Tracker updated: {now_iso()}  Refresh: {interval:g}s  Ctrl-C to stop")
            print(tracker_table())
            sys.stdout.flush()
            time.sleep(interval)
    except KeyboardInterrupt:
        print()


def confirm_delete_from_answer(task_id: str, answer: str) -> bool:
    return answer.strip() == task_id


def confirm_delete(task_id: str, proto_dir: Path) -> bool:
    print(f"Delete proto-task {task_id!r}?")
    print(f"- Remove row from {rel(TRACKER)}")
    print(f"- Delete folder {rel(proto_dir)}")
    answer = input(f"Type {task_id!r} to confirm: ").strip()
    return confirm_delete_from_answer(task_id, answer)


def normalize_source_batch(source_batch: str) -> str:
    source_batch = source_batch.strip()
    if not source_batch:
        raise SystemExit("source batch cannot be empty")
    return source_batch if source_batch.endswith(".csv") else f"{source_batch}.csv"


def proto_task_dir(task_id: str) -> Path:
    proto_dir = PROTO_DIR / task_id
    proto_parent = PROTO_DIR.resolve()
    resolved_proto_dir = proto_dir.resolve()
    if resolved_proto_dir.parent != proto_parent:
        raise SystemExit(f"refusing to delete unexpected path: {proto_dir}")
    if proto_dir.exists() and not proto_dir.is_dir():
        raise SystemExit(f"refusing to delete non-directory proto path: {rel(proto_dir)}")
    return proto_dir


def delete_proto_task(task_id: str) -> int:
    rows = load_tracker()
    target = next((row for row in rows if row["task_id"] == task_id), None)
    if target is None:
        raise SystemExit(f"task not tracked: {task_id}")

    proto_dir = proto_task_dir(task_id)

    if not confirm_delete(task_id, proto_dir):
        print("Cancelled.")
        return 0

    if proto_dir.exists():
        shutil.rmtree(proto_dir)
    save_tracker([row for row in rows if row["task_id"] != task_id])
    print(f"Deleted {task_id}.")
    return 0


def confirm_delete_source(
    source_batch: str, targets: list[dict[str, str]], duplicate_count: int
) -> bool:
    print(f"Delete {len(targets)} proto-task(s) from {source_batch!r}?")
    print(f"- Remove matching rows from {rel(TRACKER)}")
    if duplicate_count:
        print(f"- Remove {duplicate_count} matching row(s) from {rel(DUPLICATES)}")
    print(f"- Delete folders under {rel(PROTO_DIR)}:")
    for row in targets:
        print(f"  - {row['task_id']}")
    answer = input(f"Type {source_batch!r} to confirm: ").strip()
    return answer == source_batch


def delete_source_batch(source_batch: str) -> int:
    source_batch = normalize_source_batch(source_batch)
    rows = load_tracker()
    targets = [row for row in rows if row["source_batch"] == source_batch]
    if not targets:
        raise SystemExit(f"no tracked tasks from source batch: {source_batch}")

    proto_dirs = [proto_task_dir(row["task_id"]) for row in targets]
    duplicates = load_duplicates()
    duplicate_count = sum(
        1 for row in duplicates if row["source_batch"] == source_batch
    )

    if not confirm_delete_source(source_batch, targets, duplicate_count):
        print("Cancelled.")
        return 0

    for proto_dir in proto_dirs:
        if proto_dir.exists():
            shutil.rmtree(proto_dir)
    save_tracker([row for row in rows if row["source_batch"] != source_batch])
    if duplicate_count:
        save_duplicates(
            [row for row in duplicates if row["source_batch"] != source_batch]
        )
    print(f"Deleted {len(targets)} proto-task(s) from {source_batch}.")
    return 0


PROMOTION_REQUIRED_PATHS = (
    "instruction.md",
    "task.toml",
    "environment/Dockerfile",
    "solution",
)
PROMOTION_EXCLUDED_DIRS = {"tmp", ".cache", "__pycache__"}


def promotion_task_id(task_id: str, rows: list[dict[str, str]]) -> str:
    number = next_task_number(rows)
    while True:
        production_task_id = f"{number}_{task_id}"
        if not (TASKS_DIR / production_task_id).exists():
            return production_task_id
        number += 1


def promote_ignore(_directory: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if name in PROMOTION_EXCLUDED_DIRS
        or (name.startswith(".codex_") and name.endswith(".json"))
    }


def update_promoted_task_toml(task_toml: Path, production_task_id: str) -> None:
    lines = task_toml.read_text(encoding="utf-8").splitlines(keepends=True)
    in_metadata = False
    replaced = False
    updated = []
    for line in lines:
        stripped = line.strip()
        if stripped == "[metadata]":
            in_metadata = True
        elif stripped.startswith("[") and stripped.endswith("]"):
            in_metadata = False

        if in_metadata and re.match(r"\s*task_id\s*=", line):
            indent = line[: len(line) - len(line.lstrip())]
            updated.append(f'{indent}task_id = "{production_task_id}"\n')
            replaced = True
        else:
            updated.append(line)

    if not replaced:
        raise RuntimeError(f"missing [metadata].task_id in {rel(task_toml)}")
    task_toml.write_text("".join(updated), encoding="utf-8")


def validate_promotable_task(task_id: str, row: dict[str, str], proto_dir: Path) -> None:
    if row["solution"] != "ok":
        label = STATUS_LABELS.get(row["solution"], row["solution"])
        raise SystemExit(f"{task_id}: solution is {label}; only ok tasks can be promoted")
    if not proto_dir.exists():
        raise SystemExit(f"missing proto-task folder: {rel(proto_dir)}")
    for name in PROMOTION_REQUIRED_PATHS:
        path = proto_dir / name
        if not path.exists():
            raise SystemExit(f"cannot promote {task_id}; missing {rel(path)}")


def archived_proto_task_dir(task_id: str) -> Path:
    archive_dir = ARCHIVE_DIR / task_id
    archive_parent = ARCHIVE_DIR.resolve()
    resolved_archive_dir = archive_dir.resolve()
    if resolved_archive_dir.parent != archive_parent:
        raise SystemExit(f"refusing to archive unexpected path: {archive_dir}")
    if archive_dir.exists():
        raise SystemExit(f"archive path already exists: {rel(archive_dir)}")
    return archive_dir


def archive_proto_task(proto_dir: Path, archive_dir: Path) -> None:
    ARCHIVE_DIR.mkdir(exist_ok=True)
    shutil.move(str(proto_dir), str(archive_dir))


def confirm_promote(task_id: str, proto_dir: Path, target_dir: Path, archive_dir: Path) -> bool:
    print(f"Promote proto-task {task_id!r}?")
    print(f"- Copy {rel(proto_dir)} to {rel(target_dir)}")
    print(f"- Update copied task.toml metadata task_id to {target_dir.name!r}")
    print(f"- Remove row from {rel(TRACKER)}")
    print(f"- Move {rel(proto_dir)} to {rel(archive_dir)}")
    answer = input(f"Type {task_id!r} to confirm: ").strip()
    return confirm_delete_from_answer(task_id, answer)


def promote_proto_task(task_id: str) -> int:
    rows = load_tracker()
    row = next((row for row in rows if row["task_id"] == task_id), None)
    if row is None:
        raise SystemExit(f"task not tracked: {task_id}")

    proto_dir = proto_task_dir(task_id)
    validate_promotable_task(task_id, row, proto_dir)

    production_task_id = promotion_task_id(task_id, rows)
    target_dir = TASKS_DIR / production_task_id
    if target_dir.exists():
        raise SystemExit(f"target task already exists: {rel(target_dir)}")

    archive_dir = archived_proto_task_dir(task_id)

    if not confirm_promote(task_id, proto_dir, target_dir, archive_dir):
        print("Cancelled.")
        return 0

    try:
        shutil.copytree(proto_dir, target_dir, ignore=promote_ignore)
        update_promoted_task_toml(target_dir / "task.toml", production_task_id)
        archive_proto_task(proto_dir, archive_dir)
    except Exception:
        if target_dir.exists():
            shutil.rmtree(target_dir)
        raise

    save_tracker([row for row in rows if row["task_id"] != task_id])
    print(f"Promoted {task_id} to {rel(target_dir)} and archived {rel(archive_dir)}.")
    return 0


def downstream_stages(stage: str) -> tuple[str, ...]:
    if stage not in STAGES:
        raise SystemExit(f"stage must be one of: {', '.join(STAGES)}")
    return STAGES[STAGES.index(stage) + 1 :]


def reset_paths(proto_dir: Path, stages: tuple[str, ...]) -> list[Path]:
    paths = []
    for stage in stages:
        for name in RESET_STAGE_FILES.get(stage, ()):
            path = proto_dir / name
            if path.exists():
                paths.append(path)
    return paths


def confirm_reset_from_answer(answer: str) -> bool:
    return answer.strip().lower() == "y"


def confirm_reset(task_id: str, stage: str, paths: list[Path]) -> bool:
    print(f"All steps after {stage!r} for task {task_id!r} will be deleted.")
    print("Files to be deleted are:")
    if paths:
        for path in paths:
            print(f"- {rel(path)}")
    else:
        print("- None")
    answer = input("Proceed? [y/N]: ")
    return confirm_reset_from_answer(answer)


def reset_task(task_id: str, stage: str) -> int:
    stages = downstream_stages(stage)
    rows = load_tracker()
    row = next((row for row in rows if row["task_id"] == task_id), None)
    if row is None:
        raise SystemExit(f"task not tracked: {task_id}")

    proto_dir = proto_task_dir(task_id)
    paths = reset_paths(proto_dir, stages)

    if not stages:
        print(f"No steps after {stage!r} for task {task_id!r}; nothing to reset.")
        return 0

    if not confirm_reset(task_id, stage, paths):
        print("Cancelled.")
        return 0

    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    for reset_stage in stages:
        row[reset_stage] = ""
    row["updated_at"] = now_iso()
    save_tracker(rows)
    print(f"Reset {task_id} after {stage}.")
    return 0


def restore_duplicate(source_batch: str, source_row: str) -> int:
    source_batch = normalize_source_batch(source_batch)
    source_row = source_row.strip()
    if not source_row:
        raise SystemExit("source row cannot be empty")

    source_key = (source_batch, source_row)
    rows = load_tracker()
    if any((row["source_batch"], row["source_row"]) == source_key for row in rows):
        raise SystemExit(f"source row already tracked: {source_batch}:{source_row}")

    duplicates = load_duplicates()
    if not any(
        (row["source_batch"], row["source_row"]) == source_key
        for row in duplicates
    ):
        raise SystemExit(
            f"source row is not recorded as duplicate: {source_batch}:{source_row}"
        )

    source = batch_row(source_batch, source_row)
    task_id = import_batch_row(
        rows,
        source_batch,
        source_row,
        source,
        f"{source_batch} source row {source_row}",
    )
    save_duplicates(
        [
            row
            for row in duplicates
            if (row["source_batch"], row["source_row"]) != source_key
        ]
    )
    print(f"Restored duplicate {source_batch}:{source_row} as {task_id}.")
    return 0


def session_metadata_path(task_id: str, stage: str) -> Path:
    return PROTO_DIR / task_id / f".codex_{stage}.json"


def resume_codex(task_id: str, stage: str) -> int:
    if stage not in STAGES:
        raise SystemExit(f"stage must be one of: {', '.join(STAGES)}")
    rows = load_tracker()
    row = next((row for row in rows if row["task_id"] == task_id), None)
    if row is None:
        raise SystemExit(f"task not tracked: {task_id}")
    if row[stage] != "wait":
        label = STATUS_LABELS.get(row[stage], row[stage])
        raise SystemExit(
            f"{task_id}: {stage} is {label}; only waiting tasks can be resumed"
        )

    metadata_path = session_metadata_path(task_id, stage)
    if not metadata_path.exists():
        raise SystemExit(f"missing Codex session metadata: {rel(metadata_path)}")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"failed to parse {rel(metadata_path)}: {exc}") from exc
    thread_id = metadata.get("thread_id")
    if not isinstance(thread_id, str) or not thread_id:
        raise SystemExit(f"missing thread_id in {rel(metadata_path)}")

    print(
        f"Opening Codex session {thread_id} for {task_id} {stage}...",
        file=sys.stderr,
    )
    os.execvp(CODEX, [CODEX, "resume", thread_id])
    return 0


def self_check() -> None:
    assert slugify("Slug: `Trajectory H-bonds!`") == "trajectory_h_bonds"
    assert repo_number("12_traj_ana_hbonds") == 12
    assert repo_number("traj_ana_hbonds") is None
    assert status_from_text("status: ok\n") == "ok"
    assert status_from_text("\nstatus: ok\n") == "ok"
    assert status_from_text("status: redo\n") == "redo"
    assert status_from_text("Prepared with `status: ok`.\n") is None
    assert status_from_text("status: good_to_go\n") is None
    assert unique_task_id("Slug: Self Check!", []) == "self_check"
    assert unique_task_id("Self Check", [{"task_id": "self_check"}]) == "self_check_variant"
    assert alpha_suffix(1) == "a"
    assert alpha_suffix(27) == "aa"
    assert duplicate_from_text(
        "duplicate: yes\nduplicate_of: tasks/1_demo\nreason: same task\n"
    ) == (True, "tasks/1_demo", "same task")
    assert duplicate_from_text("duplicate: no\nreason: new task\n") == (
        False,
        "",
        "new task",
    )
    assert ready({"gathering": "ok", "preparation": ""}, "preparation")
    assert ready({"preparation": "ok", "solution": ""}, "solution")
    assert ready({"gathering": "redo", "preparation": "", "solution": ""}, "gathering")
    assert not ready(
        {"gathering": "redo", "preparation": "ok", "solution": ""}, "gathering"
    )
    assert not ready(
        {"gathering": "redo", "preparation": "", "solution": "ok"}, "gathering"
    )
    table = format_table(
        ["Task ID", "Source", "Gathering", "Preparation"],
        [["1_demo", "Batch1.csv:1", status_cell("", False), status_cell("ok", False)]],
    )
    assert "created_at" not in table
    assert "updated_at" not in table
    assert "pending" in table
    assert "ok" in table
    assert not confirm_delete_from_answer("task_a", "task_b")
    assert confirm_delete_from_answer("task_a", "task_a")
    assert downstream_stages("gathering") == ("preparation", "solution")
    assert downstream_stages("preparation") == ("solution",)
    assert downstream_stages("solution") == ()
    assert confirm_reset_from_answer("y")
    assert confirm_reset_from_answer("Y")
    assert not confirm_reset_from_answer("n")
    assert not confirm_reset_from_answer("task_a")
    assert normalize_source_batch("Batch3") == "Batch3.csv"
    assert normalize_source_batch("Batch3.csv") == "Batch3.csv"
    assert empty_batch_row({"id": "", "Task": "   "})
    assert not empty_batch_row({"id": "7", "Task": ""})
    assert parse_watch_interval(None) == 2.0
    assert parse_watch_interval("1") == 1.0
    assert parse_watch_interval("0.5") == 0.5
    try:
        parse_watch_interval("0")
    except SystemExit as exc:
        assert str(exc) == "watch interval must be greater than 0"
    else:
        raise AssertionError("parse_watch_interval accepted zero")
    try:
        parse_watch_interval("soon")
    except SystemExit as exc:
        assert str(exc) == "watch interval must be a number of seconds"
    else:
        raise AssertionError("parse_watch_interval accepted non-number")


def usage() -> str:
    return (
        "usage: task_tracker.py import-batches | "
        "claim <gathering|preparation|solution> | "
        "reset <task_id> <gathering|preparation|solution> | "
        "delete <task_id> | delete-source <Batch3|Batch3.csv> | "
        "promote <task_id> | "
        "restore-duplicate <Batch3|Batch3.csv> <source_row> | "
        "resume-codex <gathering|preparation|solution> <task_id> | "
        "refresh | list [--watch [seconds]] | --self-check"
    )


def main(argv: list[str]) -> None:
    if argv == ["--self-check"]:
        self_check()
        return
    if argv == ["import-batches"]:
        import_batches()
        return
    if len(argv) == 2 and argv[0] == "claim":
        claim(argv[1])
        return
    if len(argv) == 2 and argv[0] == "delete":
        raise SystemExit(delete_proto_task(argv[1]))
    if len(argv) == 2 and argv[0] == "delete-source":
        raise SystemExit(delete_source_batch(argv[1]))
    if len(argv) == 2 and argv[0] == "promote":
        raise SystemExit(promote_proto_task(argv[1]))
    if len(argv) == 3 and argv[0] == "reset":
        raise SystemExit(reset_task(argv[1], argv[2]))
    if len(argv) == 3 and argv[0] == "restore-duplicate":
        raise SystemExit(restore_duplicate(argv[1], argv[2]))
    if len(argv) == 3 and argv[0] == "resume-codex":
        raise SystemExit(resume_codex(argv[2], argv[1]))
    if argv == ["refresh"]:
        refresh()
        return
    if argv == ["list"]:
        list_tracker()
        return
    if 2 <= len(argv) <= 3 and argv[:2] == ["list", "--watch"]:
        watch_tracker(parse_watch_interval(argv[2] if len(argv) == 3 else None))
        return
    raise SystemExit(usage())


if __name__ == "__main__":
    main(sys.argv[1:])
