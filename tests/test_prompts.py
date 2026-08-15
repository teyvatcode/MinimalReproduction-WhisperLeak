from __future__ import annotations

from collections import Counter

from whisperleak_minimal.prepare import build_manifest, load_prompts


def test_prompt_counts_and_unique_ids(tmp_path):
    prompts = load_prompts()
    assert len(prompts) == 60
    assert len({row["prompt_id"] for row in prompts}) == 60
    assert len({row["prompt"] for row in prompts}) == 60
    counts = Counter((row["topic"], row["split"]) for row in prompts)
    for topic in ("astronomy", "gardening"):
        assert counts[(topic, "train")] == 20
        assert counts[(topic, "validation")] == 5
        assert counts[(topic, "test")] == 5


def test_manifest_keeps_prompts_in_one_split(tmp_path):
    destination, jobs = build_manifest(output_path=tmp_path / "requests.jsonl")
    assert destination.exists()
    assert len(jobs) == 60
    prompt_splits = {}
    repetitions = Counter()
    for job in jobs:
        prompt_splits.setdefault(job["prompt_id"], set()).add(job["split"])
        repetitions[job["prompt_id"]] += 1
    assert all(len(splits) == 1 for splits in prompt_splits.values())
    assert set(repetitions.values()) == {1}
