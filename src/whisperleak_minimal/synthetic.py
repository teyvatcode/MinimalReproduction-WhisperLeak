from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np

from .config import project_path
from .io_utils import read_jsonl, write_jsonl


def generate_synthetic(
    manifest_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    manifest = Path(manifest_path) if manifest_path else project_path("data", "manifests", "requests.jsonl")
    destination = Path(output_path) if output_path else project_path("data", "processed", "synthetic_metadata.jsonl")
    rows = []
    for job in read_jsonl(manifest):
        seed_bytes = hashlib.sha256(job["request_id"].encode("utf-8")).digest()[:8]
        seed = int.from_bytes(seed_bytes, "little")
        rng = np.random.default_rng(seed)
        label = int(job["label"])
        length = max(12, int(rng.normal(44 + 12 * label, 5)))
        size_center = 210 + 45 * label
        iat_center = 0.026 + 0.015 * label
        sizes = np.maximum(40, rng.normal(size_center, 22, size=length)).round().astype(int).tolist()
        iats = [0.0] + np.maximum(0.001, rng.normal(iat_center, 0.007, size=length - 1)).tolist()
        rows.append(
            {
                "schema_version": 1,
                "request_id": job["request_id"],
                "prompt_id": job["prompt_id"],
                "topic": job["topic"],
                "label": label,
                "split": job["split"],
                "repetition": int(job["repetition"]),
                "collection_order": int(job["collection_order"]),
                "mode": "synthetic",
                "source": "synthetic",
                "status": "ok",
                "sizes": sizes,
                "iats_s": iats,
                "event_count": length,
                "total_observed_bytes": sum(sizes),
                "elapsed_s": sum(iats),
                "warning": "Synthetic data validates code only and is not experimental evidence.",
            }
        )
    write_jsonl(destination, rows)
    return destination, rows
