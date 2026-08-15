from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from .doctor import find_wireshark_tool


class PacketCapture:
    def __init__(self, output_path: str | Path, config: dict[str, Any]) -> None:
        self.output_path = Path(output_path)
        self.config = config
        self.process: subprocess.Popen[str] | None = None
        self.dumpcap = find_wireshark_tool("dumpcap", config)

    def start(self) -> None:
        if not self.dumpcap:
            raise RuntimeError("dumpcap was not found; install Wireshark or update config.json")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        if self.output_path.exists():
            self.output_path.unlink()
        capture = self.config["capture"]
        command = [
            str(self.dumpcap),
            "-q",
            "-i",
            str(capture["interface"]),
            "-f",
            str(capture["capture_filter"]),
            "-w",
            str(self.output_path),
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        time.sleep(float(capture["start_delay_seconds"]))
        if self.process.poll() is not None:
            stderr = self.process.stderr.read() if self.process.stderr else ""
            raise RuntimeError(f"dumpcap exited before capture started: {stderr.strip()}")

    def stop(self) -> None:
        if not self.process:
            return
        time.sleep(float(self.config["capture"]["stop_delay_seconds"]))
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process = None
        if not self.output_path.exists() or self.output_path.stat().st_size == 0:
            raise RuntimeError(f"Capture file was not created: {self.output_path}")

    def __enter__(self) -> "PacketCapture":
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.stop()
