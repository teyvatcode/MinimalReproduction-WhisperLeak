from __future__ import annotations

import csv
import subprocess
from pathlib import Path
from typing import Any, Iterable

from .config import load_config, project_path
from .doctor import find_wireshark_tool
from .io_utils import read_jsonl, write_jsonl


FIELDS = [
    "frame.time_epoch",
    "tcp.stream",
    "ip.src",
    "ipv6.src",
    "tcp.srcport",
    "tcp.dstport",
    "tcp.len",
    "tcp.analysis.retransmission",
    "tcp.analysis.fast_retransmission",
    "tcp.analysis.spurious_retransmission",
    "tcp.analysis.out_of_order",
    "tcp.analysis.lost_segment",
    "tls.record.content_type",
    "tls.record.opaque_type",
    "tls.record.length",
    "tls.handshake.extensions_server_name",
    "http.request.method",
    "http.request.uri",
    "tcp.payload",
]


def _split_ints(value: str) -> list[int]:
    result = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            result.append(int(item))
        except ValueError:
            continue
    return result


def read_tshark_rows(
    pcap_path: str | Path,
    tshark: Path,
    capture_port: int = 443,
) -> list[dict[str, str]]:
    command = [
        str(tshark),
        "-r",
        str(pcap_path),
        "-Y",
        f"tcp.port == {capture_port}",
        "-T",
        "fields",
        "-E",
        "header=y",
        "-E",
        "separator=/t",
        "-E",
        "quote=n",
        "-E",
        "occurrence=a",
        "-E",
        "aggregator=,",
    ]
    for field in FIELDS:
        command.extend(["-e", field])
    completed = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if completed.returncode != 0:
        raise RuntimeError(f"tshark failed for {pcap_path}: {completed.stderr.strip()}")
    reader = csv.DictReader(completed.stdout.splitlines(), delimiter="\t")
    return [dict(row) for row in reader]


def choose_target_stream(
    rows: Iterable[dict[str, str]],
    target_hostname: str,
    server_port: int,
    lower_epoch: float,
    upper_epoch: float,
) -> tuple[str, str]:
    rows = list(rows)
    connect_authority = f"{target_hostname}:443"
    connect_streams: set[str] = set()
    for row in rows:
        stream = row.get("tcp.stream", "")
        if not stream:
            continue
        try:
            epoch = float(row.get("frame.time_epoch", "0"))
        except ValueError:
            continue
        if not (lower_epoch <= epoch <= upper_epoch):
            continue
        method = row.get("http.request.method", "").upper()
        uri = row.get("http.request.uri", "")
        payload_hex = row.get("tcp.payload", "").replace(":", "")
        try:
            payload_text = bytes.fromhex(payload_hex).decode("ascii", errors="ignore")
        except ValueError:
            payload_text = ""
        if (method == "CONNECT" and uri == connect_authority) or (
            f"CONNECT {connect_authority} " in payload_text
        ):
            connect_streams.add(stream)
    if len(connect_streams) == 1:
        return next(iter(connect_streams)), "http_connect"
    if len(connect_streams) > 1:
        raise ValueError(
            f"Multiple proxy CONNECT streams matched {connect_authority}: {sorted(connect_streams)}"
        )

    sni_streams = {
        row.get("tcp.stream", "")
        for row in rows
        if target_hostname in row.get("tls.handshake.extensions_server_name", "")
        and lower_epoch <= float(row.get("frame.time_epoch", "0") or 0) <= upper_epoch
    }
    sni_streams.discard("")
    if len(sni_streams) == 1:
        return next(iter(sni_streams)), "tls_sni"
    if len(sni_streams) > 1:
        raise ValueError(
            f"Multiple TLS SNI streams matched {target_hostname}: {sorted(sni_streams)}"
        )
    raise ValueError(
        f"No stream was cryptographically or explicitly associated with {target_hostname}; "
        "refusing to guess from traffic volume"
    )


def extract_sequence_from_rows(
    rows: Iterable[dict[str, str]],
    *,
    stream_id: str,
    server_port: int,
    lower_epoch: float,
    upper_epoch: float,
) -> tuple[list[int], list[float], str]:
    tls_events: list[tuple[float, int]] = []
    tcp_events: list[tuple[float, int]] = []
    for row in rows:
        if row.get("tcp.stream", "") != stream_id:
            continue
        try:
            epoch = float(row.get("frame.time_epoch", "0"))
            src_port = int(row.get("tcp.srcport", "0"))
        except ValueError:
            continue
        if src_port != server_port or not (lower_epoch <= epoch <= upper_epoch):
            continue

        anomaly_fields = (
            "tcp.analysis.retransmission",
            "tcp.analysis.fast_retransmission",
            "tcp.analysis.spurious_retransmission",
            "tcp.analysis.out_of_order",
            "tcp.analysis.lost_segment",
        )
        anomalies = [field for field in anomaly_fields if row.get(field, "")]
        if anomalies:
            raise ValueError(
                f"TCP anomaly in selected response stream at epoch {epoch}: {', '.join(anomalies)}"
            )

        try:
            tcp_length = int(row.get("tcp.len", "0") or 0)
        except ValueError:
            tcp_length = 0
        if tcp_length > 0:
            tcp_events.append((epoch, tcp_length))

        lengths = _split_ints(row.get("tls.record.length", ""))
        content_types = _split_ints(row.get("tls.record.content_type", ""))
        opaque_types = _split_ints(row.get("tls.record.opaque_type", ""))
        record_types = content_types + opaque_types
        if record_types and len(record_types) == len(lengths):
            lengths = [length for length, kind in zip(lengths, record_types) if kind == 23]
        elif record_types:
            # A type/length mismatch means tshark did not expose enough information
            # to identify application-data records safely for this frame.
            lengths = []
        for length in lengths:
            if length > 0:
                tls_events.append((epoch, length))

    events = tls_events if len(tls_events) >= 2 else tcp_events
    source = "tls_record" if len(tls_events) >= 2 else "tcp_payload"
    if len(events) < 2:
        raise ValueError("Fewer than two usable server-to-client metadata events were extracted")
    events.sort(key=lambda pair: pair[0])
    sizes = [size for _, size in events]
    timestamps = [timestamp for timestamp, _ in events]
    iats = [0.0]
    iats.extend(max(0.0, current - previous) for previous, current in zip(timestamps, timestamps[1:]))
    return sizes, iats, source


def extract_one(record: dict[str, Any], rows: list[dict[str, str]], config: dict[str, Any]) -> dict[str, Any]:
    identification_lower = float(record["started_epoch"]) - 0.2
    identification_upper = float(record["finished_epoch"]) + 0.2
    response_headers = record.get("response_headers_epoch")
    response_lower = float(response_headers or record["started_epoch"]) - 0.05
    response_upper = identification_upper
    server_port = int(config["capture"]["server_port"])
    stream_id, mapping_method = choose_target_stream(
        rows,
        target_hostname=str(config["capture"]["target_hostname"]),
        server_port=server_port,
        lower_epoch=identification_lower,
        upper_epoch=identification_upper,
    )
    sizes, iats, source = extract_sequence_from_rows(
        rows,
        stream_id=stream_id,
        server_port=server_port,
        lower_epoch=response_lower,
        upper_epoch=response_upper,
    )
    return {
        "schema_version": 1,
        "request_id": record["request_id"],
        "prompt_id": record["prompt_id"],
        "topic": record["topic"],
        "label": int(record["label"]),
        "split": record["split"],
        "repetition": int(record["repetition"]),
        "collection_order": int(record["collection_order"]),
        "mode": "tls",
        "source": source,
        "status": "ok",
        "sizes": sizes,
        "iats_s": iats,
        "event_count": len(sizes),
        "total_observed_bytes": sum(sizes),
        "elapsed_s": sum(iats),
        "tcp_stream": stream_id,
        "mapping_method": mapping_method,
        "identification_window_epoch": [identification_lower, identification_upper],
        "extraction_window_epoch": [response_lower, response_upper],
        "pcap_path": record["pcap_path"],
        "model_requested": record.get("model_requested"),
        "model_returned": record.get("model_returned"),
        "system_fingerprint": record.get("system_fingerprint"),
    }


def extract_all(
    *,
    config_path: str | Path | None = None,
    observations_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    config = load_config(config_path)
    source_path = Path(observations_path) if observations_path else project_path("data", "raw", "tls_observations.jsonl")
    destination = Path(output_path) if output_path else project_path("data", "processed", "tls_metadata.jsonl")
    tshark = find_wireshark_tool("tshark", config)
    if not tshark:
        raise RuntimeError("tshark was not found")

    output: list[dict[str, Any]] = []
    for record in read_jsonl(source_path):
        if record.get("status") != "ok" or not record.get("pcap_path"):
            continue
        try:
            rows = read_tshark_rows(
                record["pcap_path"],
                tshark,
                capture_port=int(config["capture"]["server_port"]),
            )
            output.append(extract_one(record, rows, config))
        except Exception as exc:
            output.append(
                {
                    "schema_version": 1,
                    "request_id": record["request_id"],
                    "prompt_id": record["prompt_id"],
                    "topic": record["topic"],
                    "label": int(record["label"]),
                    "split": record["split"],
                    "source": "tls_extraction",
                    "status": "error",
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                    "pcap_path": record["pcap_path"],
                }
            )
    write_jsonl(destination, output)
    return destination, output
