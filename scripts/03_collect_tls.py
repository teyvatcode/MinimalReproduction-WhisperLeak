from __future__ import annotations

import argparse

import _bootstrap  # noqa: F401
from whisperleak_minimal.collect import collect

def main() -> None:
    parser = argparse.ArgumentParser(description="Collect one pcap per DeepSeek request plus SSE metadata")
    parser.add_argument("--limit", type=int, default=None, help="Only collect this many pending requests")
    parser.add_argument("--config", default=None, help="Experiment config JSON")
    parser.add_argument(
        "--manifest",
        default="data/manifests/requests.jsonl",
        help="Frozen request manifest",
    )
    parser.add_argument(
        "--output",
        default="data/raw/proxy_tls_observations.jsonl",
        help="Append-only TLS observation log",
    )
    parser.add_argument(
        "--pcap-dir",
        default="data/raw/pcaps_proxy_tls",
        help="Directory for independent capture attempts",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=2,
        help="Maximum attempts per request before it is skipped (default: 2)",
    )
    args = parser.parse_args()
    success, errors, destination = collect(
        mode="tls",
        limit=args.limit,
        config_path=args.config,
        manifest_path=args.manifest,
        output_path=args.output,
        pcap_directory=args.pcap_dir,
        max_attempts_per_request=args.max_attempts,
    )
    print(f"Finished: {success} successful, {errors} errors. Output: {destination}")


if __name__ == "__main__":
    main()
