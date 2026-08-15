from __future__ import annotations

import argparse

import _bootstrap  # noqa: F401
from whisperleak_minimal.doctor import run_doctor


def main() -> None:
    parser = argparse.ArgumentParser(description="Check local TLS experiment prerequisites")
    parser.add_argument("--config", default=None, help="Experiment config JSON")
    args = parser.parse_args()
    status = run_doctor(args.config)
    checks = {
        "Python dependencies": all(status["packages"].values()),
        "DeepSeek API key configured": status["deepseek_api_key_set"],
        "dumpcap available": bool(status["dumpcap"]),
        "tshark available": bool(status["tshark"]),
        "configured loopback interface visible": status["configured_interface_found"],
        "Configured local proxy reachable": status["proxy_reachable"],
    }
    print("TLS preflight (no DeepSeek request and no packet capture):")
    for name, passed in checks.items():
        print(f"  {'PASS' if passed else 'FAIL'}  {name}")
    print(f"  proxy: {status['proxy_url']}")
    print(f"  interface: {status['configured_interface']}")
    if not all(checks.values()):
        raise SystemExit(1)
    print("Preflight passed. It is safe to proceed to a limited TLS collection run.")


if __name__ == "__main__":
    main()
