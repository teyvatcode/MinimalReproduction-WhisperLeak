from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx


def utc_iso(epoch: float | None = None) -> str:
    value = datetime.fromtimestamp(epoch if epoch is not None else time.time(), tz=timezone.utc)
    return value.isoformat()


@dataclass
class StreamObservation:
    sizes: list[int]
    iats_s: list[float]
    event_epochs: list[float]
    response_text: str
    model_returned: str | None
    system_fingerprint: str | None
    http_status: int
    response_headers_epoch: float


def stream_deepseek(
    *,
    api_key: str,
    prompt: str,
    config: dict[str, Any],
) -> StreamObservation:
    api = config["api"]
    payload = {
        "model": api["model"],
        "messages": [
            {"role": "system", "content": api["system_prompt"]},
            {"role": "user", "content": prompt},
        ],
        "stream": True,
        "thinking": {"type": api["thinking"]},
        "temperature": api["temperature"],
        "max_tokens": api["max_tokens"],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
        "Connection": "close",
        "User-Agent": "whisperleak-minimal-reproduction/0.1",
    }
    sizes: list[int] = []
    iats: list[float] = []
    epochs: list[float] = []
    content_parts: list[str] = []
    model_returned: str | None = None
    system_fingerprint: str | None = None
    previous_monotonic: float | None = None
    response_headers_epoch = 0.0

    timeout = httpx.Timeout(float(api["timeout_seconds"]))
    url = api["base_url"].rstrip("/") + api["endpoint"]
    # A fresh client and Connection: close make each request easier to match to one pcap.
    with httpx.Client(
        timeout=timeout,
        http2=False,
        proxy=api.get("proxy_url"),
        trust_env=False,
    ) as client:
        with client.stream("POST", url, headers=headers, json=payload) as response:
            response_headers_epoch = time.time()
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break

                now_monotonic = time.perf_counter()
                now_epoch = time.time()
                sizes.append(len(line.encode("utf-8")))
                epochs.append(now_epoch)
                iats.append(0.0 if previous_monotonic is None else now_monotonic - previous_monotonic)
                previous_monotonic = now_monotonic

                try:
                    event = json.loads(data)
                except json.JSONDecodeError:
                    continue
                model_returned = event.get("model") or model_returned
                system_fingerprint = event.get("system_fingerprint") or system_fingerprint
                for choice in event.get("choices", []):
                    delta = choice.get("delta") or {}
                    content = delta.get("content")
                    if content:
                        content_parts.append(content)

            status = response.status_code

    return StreamObservation(
        sizes=sizes,
        iats_s=iats,
        event_epochs=epochs,
        response_text="".join(content_parts),
        model_returned=model_returned,
        system_fingerprint=system_fingerprint,
        http_status=status,
        response_headers_epoch=response_headers_epoch,
    )


def observation_record(
    *,
    job: dict[str, Any],
    observation: StreamObservation,
    config: dict[str, Any],
    started_epoch: float,
    finished_epoch: float,
    mode: str,
    pcap_path: str | None = None,
) -> dict[str, Any]:
    response_bytes = observation.response_text.encode("utf-8")
    system_prompt = str(config["api"]["system_prompt"])
    record: dict[str, Any] = {
        "schema_version": 1,
        "request_id": job["request_id"],
        "prompt_id": job["prompt_id"],
        "topic": job["topic"],
        "label": int(job["label"]),
        "split": job["split"],
        "repetition": int(job["repetition"]),
        "collection_order": int(job["collection_order"]),
        "mode": mode,
        "source": "sse_event",
        "status": "ok",
        "model_requested": config["api"]["model"],
        "model_returned": observation.model_returned,
        "system_fingerprint": observation.system_fingerprint,
        "generation_config": {
            "max_tokens": int(config["api"]["max_tokens"]),
            "temperature": float(config["api"]["temperature"]),
            "thinking": config["api"]["thinking"],
            "system_prompt_sha256": hashlib.sha256(
                system_prompt.encode("utf-8")
            ).hexdigest(),
            "config_path": config.get("_config_path"),
        },
        "http_status": observation.http_status,
        "started_at_utc": utc_iso(started_epoch),
        "finished_at_utc": utc_iso(finished_epoch),
        "started_epoch": started_epoch,
        "response_headers_epoch": observation.response_headers_epoch,
        "first_event_epoch": observation.event_epochs[0] if observation.event_epochs else None,
        "finished_epoch": finished_epoch,
        "elapsed_s": finished_epoch - started_epoch,
        "sizes": observation.sizes,
        "iats_s": observation.iats_s,
        "event_count": len(observation.sizes),
        "total_observed_bytes": sum(observation.sizes),
        "response_text_bytes": len(response_bytes),
        "response_sha256": hashlib.sha256(response_bytes).hexdigest(),
    }
    if config["experiment"].get("store_response_text", False):
        record["response_text"] = observation.response_text
    if pcap_path:
        record["pcap_path"] = pcap_path
    return record
