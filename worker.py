from __future__ import annotations

import os
import socket
import time
import traceback

from database import (
    claim_next_job,
    initialize_database,
    mark_job_succeeded,
    recover_stale_jobs,
    schedule_retry_or_fail,
)
from processor import analyze_text

POLL_SECONDS = float(os.getenv("WORKER_POLL_SECONDS", "1"))
DELAY_SECONDS = float(os.getenv("JOB_DELAY_SECONDS", "2"))
STALE_SECONDS = int(os.getenv("JOB_STALE_SECONDS", "30"))
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


def process_one_job() -> bool:
    job = claim_next_job(WORKER_ID)
    if job is None:
        return False

    job_id = str(job["id"])
    payload = job["payload"]
    try:
        simulate_failures = int(payload.get("simulate_failures", 0))
        if int(job["attempts"]) <= simulate_failures:
            raise RuntimeError(
                f"Simulated transient failure on attempt {job['attempts']}"
            )

        result = analyze_text(str(payload["text"]), delay_seconds=DELAY_SECONDS)
        mark_job_succeeded(job_id, result)
        print(f"job={job_id} status=succeeded attempts={job['attempts']}", flush=True)
    except Exception as exc:  # pragma: no cover - integration behavior
        message = f"{type(exc).__name__}: {exc}"
        new_status = schedule_retry_or_fail(job, message)
        print(
            f"job={job_id} status={new_status} attempts={job['attempts']} error={message}",
            flush=True,
        )
        traceback.print_exc()
    return True


def main() -> None:
    initialize_database()
    print(f"worker={WORKER_ID} status=ready", flush=True)
    last_recovery = 0.0

    while True:
        now = time.monotonic()
        if now - last_recovery >= max(5, POLL_SECONDS):
            recovered = recover_stale_jobs(STALE_SECONDS)
            if recovered:
                print(f"worker={WORKER_ID} recovered_stale={recovered}", flush=True)
            last_recovery = now

        if not process_one_job():
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
