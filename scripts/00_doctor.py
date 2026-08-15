from __future__ import annotations

import json

import _bootstrap  # noqa: F401
from whisperleak_minimal.doctor import run_doctor


def main() -> None:
    result = run_doctor()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    missing = [name for name, installed in result["packages"].items() if not installed]
    if missing:
        print("\nMissing Python packages:", ", ".join(missing))
    if not result["deepseek_api_key_set"]:
        print("\nDEEPSEEK_API_KEY is not set. Offline steps still work.")
    if not result["configured_interface_found"]:
        print("\nConfigured capture interface was not found. Review the interface list above.")


if __name__ == "__main__":
    main()
