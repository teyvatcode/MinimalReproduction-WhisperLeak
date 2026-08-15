from __future__ import annotations

import time
import traceback
from pathlib import Path
from typing import Any

from .config import get_deepseek_api_key, load_config, project_path
from .deepseek_stream import observation_record, stream_deepseek, utc_iso
from .io_utils import append_jsonl, read_jsonl
from .packet_capture import PacketCapture


def _eligible_jobs(
    jobs: list[dict[str, Any]],
    existing: list[dict[str, Any]],
    *,
    max_attempts: int | None,
) -> tuple[list[dict[str, Any]], set[str], dict[str, int]]:
    completed = {row["request_id"] for row in existing if row.get("status") == "ok"}
    attempt_counts = {
        job["request_id"]: sum(
            row.get("request_id") == job["request_id"] for row in existing
        )
        for job in jobs
    }
    exhausted = {
        request_id
        for request_id, count in attempt_counts.items()
        if max_attempts is not None and count >= max_attempts and request_id not in completed
    }
    pending = [
        job
        for job in jobs
        if job["request_id"] not in completed and job["request_id"] not in exhausted
    ]
    return pending, exhausted, attempt_counts


def error_record(
    job: dict[str, Any],
    mode: str,
    exc: Exception,
    *,
    pcap_path: Path | None = None,
    capture_attempt: int | None = None,
    partial_record: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record = dict(partial_record or {})
    record.update({
        "schema_version": 1,
        "request_id": job["request_id"],
        "prompt_id": job["prompt_id"],
        "topic": job["topic"],
        "label": int(job["label"]),
        "split": job["split"],
        "repetition": int(job["repetition"]),
        "collection_order": int(job["collection_order"]),
        "mode": mode,
        "status": "error",
        "error_type": type(exc).__name__,
        "error_message": str(exc)[:1000],
        "failed_at_utc": utc_iso(),
        "traceback_tail": traceback.format_exc(limit=3)[-2000:],
    })
    if pcap_path:
        record["pcap_path"] = str(pcap_path.resolve())
    if capture_attempt is not None:
        record["capture_attempt"] = capture_attempt
    return record


def collect(
    *,
    mode: str,
    limit: int | None = None,
    config_path: str | Path | None = None,
    manifest_path: str | Path | None = None,
    output_path: str | Path | None = None,
    pcap_directory: str | Path | None = None,
    max_attempts_per_request: int | None = 2,
) -> tuple[int, int, Path]:
    if mode not in {"sse", "tls"}:
        raise ValueError("mode must be 'sse' or 'tls'")
    config = load_config(config_path)
    api_key = get_deepseek_api_key()
    if not api_key:
        raise RuntimeError("DEEPSEEK_API_KEY is not set. No API request was made.")

    manifest = Path(manifest_path) if manifest_path else project_path("data", "manifests", "requests.jsonl")
    if output_path:
        destination = Path(output_path)
    elif mode == "tls":
        destination = project_path("data", "raw", "proxy_tls_observations.jsonl")
    else:
        destination = project_path("data", "raw", "sse_observations.jsonl")
    pcap_root = (
        Path(pcap_directory)
        if pcap_directory
        else project_path("data", "raw", "pcaps_proxy_tls")
    )
    jobs = list(read_jsonl(manifest))
    existing = list(read_jsonl(destination)) if destination.exists() else []
    pending, exhausted, attempt_counts = _eligible_jobs(
        jobs,
        existing,
        max_attempts=max_attempts_per_request,
    )
    if exhausted:
        print(
            f"Skipping {len(exhausted)} request(s) that reached the "
            f"{max_attempts_per_request}-attempt limit: {', '.join(sorted(exhausted))}"
        )
    if limit is not None:
        pending = pending[:limit]

    success_count = 0
    error_count = 0
    for index, job in enumerate(pending, start=1):
        pcap_path: Path | None = None
        capture: PacketCapture | None = None
        record: dict[str, Any] | None = None
        capture_attempt: int | None = None
        try:
            if mode == "tls":
                capture_attempt = attempt_counts[job["request_id"]] + 1
                while True:
                    candidate = pcap_root / (
                        f"{job['request_id']}_attempt{capture_attempt:02d}.pcapng"
                    )
                    if not candidate.exists():
                        pcap_path = candidate
                        break
                    capture_attempt += 1
                capture = PacketCapture(pcap_path, config)
                capture.start()
            started = time.time()
            observation = stream_deepseek(api_key=api_key, prompt=job["prompt"], config=config)
            finished = time.time()
            if capture:
                capture.stop()
                capture = None
            record = observation_record(
                job=job,
                observation=observation,
                config=config,
                started_epoch=started,
                finished_epoch=finished,
                mode=mode,
                pcap_path=str(pcap_path.resolve()) if pcap_path else None,
            )
            if capture_attempt is not None:
                record["capture_attempt"] = capture_attempt
            if mode == "tls":
                from .doctor import find_wireshark_tool
                from .tls_extract import extract_one, read_tshark_rows

                tshark = find_wireshark_tool("tshark", config)
                if not tshark:
                    raise RuntimeError("tshark was not found after capture")
                rows = read_tshark_rows(
                    pcap_path,
                    tshark,
                    capture_port=int(config["capture"]["server_port"]),
                )
                validation = extract_one(record, rows, config)
                if validation["source"] != "tls_record":
                    raise ValueError(
                        "Formal TLS collection requires tls_record metadata; "
                        f"got {validation['source']}"
                    )
                record["capture_validation"] = {
                    "source": validation["source"],
                    "tcp_stream": validation["tcp_stream"],
                    "mapping_method": validation["mapping_method"],
                    "event_count": validation["event_count"],
                }
            append_jsonl(destination, record)
            success_count += 1
            print(
                f"[{index}/{len(pending)}] {job['request_id']} ok: "
                f"{record['event_count']} events, {record['elapsed_s']:.2f}s"
            )
        except Exception as exc:  # errors are recorded so a long run can resume
            if capture:
                try:
                    capture.stop()
                except Exception:
                    pass
            append_jsonl(
                destination,
                error_record(
                    job,
                    mode,
                    exc,
                    pcap_path=pcap_path,
                    capture_attempt=capture_attempt,
                    partial_record=record,
                ),
            )
            error_count += 1
            print(f"[{index}/{len(pending)}] {job['request_id']} ERROR: {exc}")
        if index < len(pending):
            time.sleep(float(config["experiment"]["delay_between_requests_seconds"]))

    return success_count, error_count, destination
