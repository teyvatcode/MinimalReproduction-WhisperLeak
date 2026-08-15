from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .config import load_config, project_path
from .io_utils import write_jsonl


REQUIRED_COLUMNS = {"prompt_id", "topic", "label", "split", "prompt"}
ALLOWED_SPLITS = {"train", "validation", "test"}


def load_prompts(path: str | Path | None = None) -> list[dict[str, Any]]:
    prompt_path = Path(path) if path else project_path("data", "prompts", "prompts.csv")
    with prompt_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_COLUMNS.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing prompt columns: {sorted(missing)}")
        rows = []
        for row in reader:
            clean = {key: (value.strip() if value is not None else "") for key, value in row.items()}
            clean["label"] = int(clean["label"])
            rows.append(clean)
    validate_prompts(rows)
    return rows


def validate_prompts(rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError("Prompt file is empty")
    prompt_ids = [row["prompt_id"] for row in rows]
    prompt_texts = [row["prompt"] for row in rows]
    if len(prompt_ids) != len(set(prompt_ids)):
        raise ValueError("prompt_id values must be unique")
    if len(prompt_texts) != len(set(prompt_texts)):
        raise ValueError("prompt text values must be unique")
    if any(row["split"] not in ALLOWED_SPLITS for row in rows):
        raise ValueError(f"split must be one of {sorted(ALLOWED_SPLITS)}")

    topics_to_labels: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        topics_to_labels[row["topic"]].add(row["label"])
    if len(topics_to_labels) != 2:
        raise ValueError(f"Expected exactly two topics, found {sorted(topics_to_labels)}")
    if any(len(labels) != 1 for labels in topics_to_labels.values()):
        raise ValueError("Each topic must map to exactly one label")
    if len({next(iter(labels)) for labels in topics_to_labels.values()}) != 2:
        raise ValueError("The two topics must have different labels")

    counts = Counter((row["topic"], row["split"]) for row in rows)
    for topic in topics_to_labels:
        expected = {"train": 20, "validation": 5, "test": 5}
        actual = {split: counts[(topic, split)] for split in ALLOWED_SPLITS}
        if actual != expected:
            raise ValueError(f"Unexpected split counts for {topic}: {actual}; expected {expected}")


def build_manifest(
    config_path: str | Path | None = None,
    prompts_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    config = load_config(config_path)
    prompts = load_prompts(prompts_path)
    repetitions = int(config["experiment"]["repetitions_per_prompt"])
    seed = int(config["experiment"]["random_seed"])
    if repetitions < 1:
        raise ValueError("repetitions_per_prompt must be positive")

    jobs: list[dict[str, Any]] = []
    for row in prompts:
        for repetition in range(1, repetitions + 1):
            jobs.append(
                {
                    "request_id": f"{row['prompt_id']}_r{repetition:02d}",
                    "prompt_id": row["prompt_id"],
                    "topic": row["topic"],
                    "label": row["label"],
                    "split": row["split"],
                    "repetition": repetition,
                    "prompt": row["prompt"],
                }
            )
    random.Random(seed).shuffle(jobs)
    for order, job in enumerate(jobs, start=1):
        job["collection_order"] = order

    destination = Path(output_path) if output_path else project_path("data", "manifests", "requests.jsonl")
    write_jsonl(destination, jobs)
    return destination, jobs
