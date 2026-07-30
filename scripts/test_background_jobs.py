from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import requests

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
PROOF_PATH = Path("docs/background-jobs-proof.txt")


def wait_for_job(job_id: str, timeout_seconds: float = 45.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        response = requests.get(f"{BASE_URL}/jobs/{job_id}", timeout=5)
        response.raise_for_status()
        job = response.json()
        if job["status"] in {"succeeded", "failed"}:
            return job
        time.sleep(0.5)
    raise AssertionError(f"Job {job_id} did not finish before timeout")


def submit(payload: dict[str, Any], key: str) -> tuple[requests.Response, float]:
    start = time.monotonic()
    response = requests.post(
        f"{BASE_URL}/jobs",
        headers={"Idempotency-Key": key},
        json=payload,
        timeout=5,
    )
    elapsed = time.monotonic() - start
    return response, elapsed


def main() -> None:
    proof: list[str] = []

    missing = requests.get(f"{BASE_URL}/jobs/00000000-0000-0000-0000-000000000000", timeout=5)
    assert missing.status_code == 404
    proof.append("unknown job -> 404")

    key = f"normal-{uuid4()}"
    payload = {"text": "Background jobs let APIs answer quickly while workers do slow work."}
    first, elapsed = submit(payload, key)
    assert first.status_code == 202, first.text
    assert elapsed < 2.0, f"202 response was too slow: {elapsed:.3f}s"
    first_body = first.json()
    proof.append(f"normal submit -> 202 in {elapsed:.3f}s")

    duplicate, duplicate_elapsed = submit(payload, key)
    assert duplicate.status_code == 202
    assert duplicate.json()["job_id"] == first_body["job_id"]
    assert duplicate.json()["reused"] is True
    proof.append(f"duplicate idempotency key -> same job in {duplicate_elapsed:.3f}s")

    completed = wait_for_job(first_body["job_id"])
    assert completed["status"] == "succeeded"
    assert completed["result"]["word_count"] > 0
    proof.append("normal job -> succeeded with structured result")

    retry_key = f"retry-{uuid4()}"
    retry_response, _ = submit(
        {
            "text": "This job intentionally fails twice before succeeding.",
            "simulate_failures": 2,
            "max_attempts": 3,
        },
        retry_key,
    )
    retry_job = wait_for_job(retry_response.json()["job_id"], timeout_seconds=60)
    assert retry_job["status"] == "succeeded"
    assert retry_job["attempts"] == 3
    proof.append("transient failure -> retried and succeeded on attempt 3")

    failure_key = f"failure-{uuid4()}"
    failure_response, _ = submit(
        {
            "text": "This job will exhaust its retries.",
            "simulate_failures": 5,
            "max_attempts": 2,
        },
        failure_key,
    )
    failed_job = wait_for_job(failure_response.json()["job_id"], timeout_seconds=45)
    assert failed_job["status"] == "failed"
    assert failed_job["attempts"] == 2

    alerts = requests.get(f"{BASE_URL}/alerts", timeout=5)
    alerts.raise_for_status()
    alert_jobs = {str(item["job_id"]) for item in alerts.json()["alerts"]}
    assert str(failed_job["id"]) in alert_jobs
    proof.append("permanent failure -> failed status and alert record")

    PROOF_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROOF_PATH.write_text("\n".join(proof) + "\n", encoding="utf-8")
    print("All background-job checks passed.")
    print(json.dumps(proof, indent=2))
    print(f"Proof written to {PROOF_PATH}")


if __name__ == "__main__":
    main()
