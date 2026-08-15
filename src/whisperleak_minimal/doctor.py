from __future__ import annotations

import importlib.util
import os
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

from .config import get_deepseek_api_key, load_config
from .prepare import load_prompts


PYTHON_PACKAGES = ["httpx", "numpy", "pandas", "sklearn", "matplotlib", "joblib"]


def find_wireshark_tool(name: str, config: dict[str, Any]) -> Path | None:
    executable = f"{name}.exe" if os.name == "nt" else name
    configured = Path(config["capture"]["wireshark_directory"]) / executable
    if configured.exists():
        return configured
    discovered = shutil.which(name)
    return Path(discovered) if discovered else None


def list_capture_interfaces(dumpcap: Path) -> list[str]:
    completed = subprocess.run(
        [str(dumpcap), "-D"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return [line for line in completed.stdout.splitlines() if line.strip()]


def run_doctor(config_path: str | Path | None = None) -> dict[str, Any]:
    config = load_config(config_path)
    prompts = load_prompts()
    package_status = {name: importlib.util.find_spec(name) is not None for name in PYTHON_PACKAGES}
    dumpcap = find_wireshark_tool("dumpcap", config)
    tshark = find_wireshark_tool("tshark", config)
    interfaces = list_capture_interfaces(dumpcap) if dumpcap else []
    configured_interface = str(config["capture"]["interface"])
    interface_found = any(
        line.startswith(configured_interface + ".") or configured_interface in line
        for line in interfaces
    )
    proxy_url = str(config["api"].get("proxy_url", ""))
    proxy_host = "127.0.0.1"
    proxy_port = int(config["capture"]["server_port"])
    proxy_reachable = False
    try:
        with socket.create_connection((proxy_host, proxy_port), timeout=1.0):
            proxy_reachable = True
    except OSError:
        pass
    return {
        "prompt_count": len(prompts),
        "packages": package_status,
        "deepseek_api_key_set": bool(get_deepseek_api_key()),
        "dumpcap": str(dumpcap) if dumpcap else None,
        "tshark": str(tshark) if tshark else None,
        "capture_interfaces": interfaces,
        "configured_interface": configured_interface,
        "configured_interface_found": interface_found,
        "proxy_url": proxy_url,
        "proxy_reachable": proxy_reachable,
    }
