from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


FEATURE_SETS = ("size", "timing", "both", "summary")


def validate_metadata_rows(rows: list[dict[str, Any]]) -> None:
    usable = [row for row in rows if row.get("status") == "ok"]
    if not usable:
        raise ValueError("No usable metadata rows were found")
    prompt_splits: dict[str, set[str]] = {}
    for row in usable:
        prompt_splits.setdefault(row["prompt_id"], set()).add(row["split"])
        if len(row.get("sizes", [])) != len(row.get("iats_s", [])):
            raise ValueError(f"Sequence length mismatch for {row['request_id']}")
    leaked = {prompt_id: splits for prompt_id, splits in prompt_splits.items() if len(splits) != 1}
    if leaked:
        raise ValueError(f"Prompt leakage across splits: {leaked}")
    for split in ("train", "validation", "test"):
        labels = {int(row["label"]) for row in usable if row["split"] == split}
        if labels != {0, 1}:
            raise ValueError(f"Split {split} does not contain both labels: {labels}")


def _pad_or_truncate(values: list[float] | list[int], length: int) -> np.ndarray:
    result = np.zeros(length, dtype=np.float64)
    usable = np.asarray(values[:length], dtype=np.float64)
    result[: len(usable)] = usable
    return result


def _sequence_percentile_length(rows: list[dict[str, Any]], key: str, percentile: float) -> int:
    lengths = [len(row.get(key, [])) for row in rows]
    if not lengths:
        raise ValueError("Cannot fit sequence length on an empty training set")
    return max(1, int(np.ceil(np.percentile(lengths, percentile))))


def _stats(values: list[float] | list[int]) -> list[float]:
    array = np.asarray(values, dtype=np.float64)
    if array.size == 0:
        return [0.0] * 8
    return [
        float(array.mean()),
        float(array.std()),
        float(array.min()),
        float(array.max()),
        float(np.quantile(array, 0.25)),
        float(np.quantile(array, 0.50)),
        float(np.quantile(array, 0.75)),
        float(array.sum()),
    ]


@dataclass
class SequenceVectorizer:
    percentile: float = 95.0
    size_length: int | None = None
    timing_length: int | None = None

    def fit(self, training_rows: list[dict[str, Any]]) -> "SequenceVectorizer":
        self.size_length = _sequence_percentile_length(training_rows, "sizes", self.percentile)
        self.timing_length = _sequence_percentile_length(training_rows, "iats_s", self.percentile)
        return self

    def transform(self, rows: list[dict[str, Any]], feature_set: str) -> np.ndarray:
        if feature_set not in FEATURE_SETS:
            raise ValueError(f"Unknown feature set: {feature_set}")
        if self.size_length is None or self.timing_length is None:
            raise RuntimeError("Vectorizer must be fit on training data first")
        vectors = []
        for row in rows:
            sizes = [float(value) for value in row.get("sizes", [])]
            iats = [float(value) for value in row.get("iats_s", [])]
            if feature_set == "size":
                vector = _pad_or_truncate(sizes, self.size_length)
            elif feature_set == "timing":
                vector = _pad_or_truncate(iats, self.timing_length)
            elif feature_set == "both":
                vector = np.concatenate(
                    [
                        _pad_or_truncate(sizes, self.size_length),
                        _pad_or_truncate(iats, self.timing_length),
                    ]
                )
            else:
                non_initial_iats = iats[1:] if len(iats) > 1 else []
                vector = np.asarray(
                    [float(len(sizes)), float(sum(sizes)), float(sum(iats))]
                    + _stats(sizes)
                    + _stats(non_initial_iats),
                    dtype=np.float64,
                )
            vectors.append(vector)
        return np.vstack(vectors)

    def feature_names(self, feature_set: str) -> list[str]:
        if self.size_length is None or self.timing_length is None:
            raise RuntimeError("Vectorizer must be fit first")
        if feature_set == "size":
            return [f"size_{index:03d}" for index in range(self.size_length)]
        if feature_set == "timing":
            return [f"iat_{index:03d}" for index in range(self.timing_length)]
        if feature_set == "both":
            return self.feature_names("size") + self.feature_names("timing")
        if feature_set == "summary":
            stat_names = ["mean", "std", "min", "max", "q25", "q50", "q75", "sum"]
            return ["event_count", "total_bytes", "total_duration"] + [
                f"size_{name}" for name in stat_names
            ] + [f"iat_{name}" for name in stat_names]
        raise ValueError(f"Unknown feature set: {feature_set}")
