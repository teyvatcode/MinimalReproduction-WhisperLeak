from __future__ import annotations

import argparse
from pathlib import Path

import _bootstrap  # noqa: F401
from whisperleak_minimal.config import project_path
from whisperleak_minimal.train import train_and_evaluate


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Random Forest models and evaluate unseen prompts")
    parser.add_argument("--input", required=True, help="Metadata JSONL file")
    parser.add_argument("--name", required=True, help="Result subdirectory name, for example sse or tls")
    parser.add_argument("--config", default=None, help="Experiment config JSON")
    args = parser.parse_args()
    output = project_path("results", args.name)
    metrics_path, results = train_and_evaluate(
        metadata_path=Path(args.input),
        output_directory=output,
        config_path=args.config,
    )
    print(f"Metrics: {metrics_path}")
    for feature_set, metrics in results["feature_sets"].items():
        print(
            f"{feature_set:8s} accuracy={metrics['accuracy']:.3f} "
            f"precision={metrics['precision']:.3f} recall={metrics['recall']:.3f} "
            f"AUPRC={metrics['auprc']:.3f}"
        )


if __name__ == "__main__":
    main()
