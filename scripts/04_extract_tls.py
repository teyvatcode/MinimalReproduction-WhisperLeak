from __future__ import annotations

from collections import Counter
import argparse

import _bootstrap  # noqa: F401
from whisperleak_minimal.tls_extract import extract_all


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract validated proxy TLS metadata")
    parser.add_argument("--config", default=None, help="Experiment config JSON")
    parser.add_argument(
        "--observations",
        default="data/raw/proxy_tls_observations.jsonl",
        help="TLS observation log",
    )
    parser.add_argument(
        "--output",
        default="data/processed/tls_metadata.jsonl",
        help="Output metadata JSONL",
    )
    args = parser.parse_args()
    destination, rows = extract_all(
        config_path=args.config,
        observations_path=args.observations,
        output_path=args.output,
    )
    counts = Counter(row.get("source", "unknown") for row in rows if row.get("status") == "ok")
    errors = sum(row.get("status") != "ok" for row in rows)
    print(f"Wrote {len(rows)} extraction records to {destination}")
    for source, count in sorted(counts.items()):
        print(f"  {source}: {count}")
    print(f"  errors: {errors}")


if __name__ == "__main__":
    main()
