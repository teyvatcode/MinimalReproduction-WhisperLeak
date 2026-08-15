from __future__ import annotations

from whisperleak_minimal.tls_extract import choose_target_stream, extract_sequence_from_rows


def _row(
    epoch,
    stream,
    src_port,
    tcp_length,
    tls_lengths="",
    tls_types="",
    tls_opaque_types="",
    sni="",
    method="",
    uri="",
    payload="",
    retransmission="",
):
    return {
        "frame.time_epoch": str(epoch),
        "tcp.stream": str(stream),
        "ip.src": "1.2.3.4",
        "ipv6.src": "",
        "tcp.srcport": str(src_port),
        "tcp.dstport": "50000" if src_port == 443 else "443",
        "tcp.len": str(tcp_length),
        "tls.record.content_type": tls_types,
        "tls.record.opaque_type": tls_opaque_types,
        "tls.record.length": tls_lengths,
        "tls.handshake.extensions_server_name": sni,
        "http.request.method": method,
        "http.request.uri": uri,
        "tcp.payload": payload,
        "tcp.analysis.retransmission": retransmission,
        "tcp.analysis.fast_retransmission": "",
        "tcp.analysis.spurious_retransmission": "",
        "tcp.analysis.out_of_order": "",
        "tcp.analysis.lost_segment": "",
    }


def test_tls_stream_selection_and_sequence():
    rows = [
        _row(10.0, 7, 50000, 200, sni="api.deepseek.com"),
        _row(10.1, 7, 443, 250, tls_lengths="120,130", tls_types="23,23"),
        _row(10.3, 7, 443, 140, tls_lengths="140", tls_types="23"),
        _row(10.2, 9, 443, 999),
    ]
    stream, method = choose_target_stream(rows, "api.deepseek.com", 443, 9.9, 10.5)
    assert stream == "7"
    assert method == "tls_sni"
    sizes, iats, source = extract_sequence_from_rows(
        rows, stream_id=stream, server_port=443, lower_epoch=9.9, upper_epoch=10.5
    )
    assert source == "tls_record"
    assert sizes == [120, 130, 140]
    assert iats == [0.0, 0.0, 0.20000000000000107]


def test_proxy_connect_selects_exact_target_stream():
    rows = [
        _row(10.0, 3, 50000, 80, method="CONNECT", uri="api.deepseek.com:443"),
        _row(10.1, 3, 8080, 200, tls_lengths="180", tls_types="23"),
        _row(10.0, 9, 8080, 999),
    ]
    stream, method = choose_target_stream(rows, "api.deepseek.com", 8080, 9.9, 10.5)
    assert stream == "3"
    assert method == "http_connect"


def test_stream_selection_refuses_largest_unidentified_stream():
    rows = [_row(10.0, 9, 8080, 999)]
    try:
        choose_target_stream(rows, "api.deepseek.com", 8080, 9.9, 10.5)
    except ValueError as exc:
        assert "refusing to guess" in str(exc)
    else:
        raise AssertionError("Expected unidentified traffic to be rejected")


def test_tls13_mixed_handshake_records_are_excluded():
    rows = [
        _row(
            10.0,
            3,
            8080,
            1300,
            tls_lengths="1210,1,42",
            tls_types="22,20",
            tls_opaque_types="23",
        ),
        _row(10.1, 3, 8080, 200, tls_lengths="180", tls_opaque_types="23"),
    ]
    sizes, _, source = extract_sequence_from_rows(
        rows, stream_id="3", server_port=8080, lower_epoch=9.9, upper_epoch=10.5
    )
    assert source == "tls_record"
    assert sizes == [42, 180]


def test_response_stream_with_retransmission_is_rejected():
    rows = [
        _row(10.0, 3, 8080, 200, tls_lengths="180", tls_opaque_types="23"),
        _row(
            10.1,
            3,
            8080,
            200,
            tls_lengths="180",
            tls_opaque_types="23",
            retransmission="1",
        ),
    ]
    try:
        extract_sequence_from_rows(
            rows, stream_id="3", server_port=8080, lower_epoch=9.9, upper_epoch=10.5
        )
    except ValueError as exc:
        assert "TCP anomaly" in str(exc)
    else:
        raise AssertionError("Expected retransmitted response data to be rejected")
