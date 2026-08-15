from __future__ import annotations

import _bootstrap  # noqa: F401
from whisperleak_minimal.synthetic import generate_synthetic


def main() -> None:
    destination, rows = generate_synthetic()
    print(f"Wrote {len(rows)} synthetic rows to {destination}")
    print("Synthetic data is only a pipeline test; it is not evidence for the paper's hypothesis.")


if __name__ == "__main__":
    main()
