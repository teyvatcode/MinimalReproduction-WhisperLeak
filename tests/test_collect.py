from __future__ import annotations

from whisperleak_minimal.collect import _eligible_jobs
from whisperleak_minimal.deepseek_stream import StreamObservation, observation_record


def test_eligible_jobs_skip_completed_and_exhausted_requests():
    jobs = [{"request_id": "ok"}, {"request_id": "failed"}, {"request_id": "new"}]
    existing = [
        {"request_id": "ok", "status": "ok"},
        {"request_id": "failed", "status": "error"},
        {"request_id": "failed", "status": "error"},
    ]
    pending, exhausted, attempts = _eligible_jobs(jobs, existing, max_attempts=2)
    assert [job["request_id"] for job in pending] == ["new"]
    assert exhausted == {"failed"}
    assert attempts == {"ok": 1, "failed": 2, "new": 0}


def test_observation_records_generation_provenance():
    job = {
        "request_id": "r1",
        "prompt_id": "p1",
        "topic": "astronomy",
        "label": 0,
        "split": "train",
        "repetition": 1,
        "collection_order": 1,
    }
    config = {
        "api": {
            "model": "model",
            "max_tokens": 120,
            "temperature": 1.0,
            "thinking": "disabled",
            "system_prompt": "short answer",
        },
        "experiment": {"store_response_text": False},
        "_config_path": "config_tls_short.json",
    }
    observation = StreamObservation(
        sizes=[10, 11],
        iats_s=[0.0, 0.1],
        event_epochs=[2.0, 2.1],
        response_text="hidden",
        model_returned="model",
        system_fingerprint="fp",
        http_status=200,
        response_headers_epoch=1.9,
    )
    record = observation_record(
        job=job,
        observation=observation,
        config=config,
        started_epoch=1.0,
        finished_epoch=3.0,
        mode="tls",
    )
    assert record["generation_config"]["max_tokens"] == 120
    assert record["generation_config"]["config_path"] == "config_tls_short.json"
    assert "response_text" not in record
