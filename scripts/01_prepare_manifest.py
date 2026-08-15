from __future__ import annotations

from collections import Counter

import _bootstrap  # noqa: F401
from whisperleak_minimal.prepare import build_manifest


def main() -> None:
    destination, jobs = build_manifest()
    counts = Counter((job["split"], job["topic"]) for job in jobs)
    print(f"Wrote {len(jobs)} request jobs to {destination}")
    for (split, topic), count in sorted(counts.items()):
        print(f"  {split:10s} {topic:12s} {count:3d}")


if __name__ == "__main__":
    main()
