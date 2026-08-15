from __future__ import annotations

import argparse

import _bootstrap  # noqa: F401
from whisperleak_minimal.collect import collect


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect application-level DeepSeek SSE metadata")
    parser.add_argument("--limit", type=int, default=None, help="Only collect this many pending requests")
    args = parser.parse_args()
    success, errors, destination = collect(mode="sse", limit=args.limit)
    print(f"Finished: {success} successful, {errors} errors. Output: {destination}")


if __name__ == "__main__":
    main()
