from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://jobuser:change-me@localhost:5432/background_jobs",
)
SCHEMA_PATH = Path(__file__).parent / "sql" / "schema.sql"


def connect() -> psycopg.Connection[Any]:
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True)


def wait_for_database(attempts: int = 30, delay_seconds: float = 1.0) -> None:
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            with connect() as connection:
                connection.execute("SELECT 1")
            return
        except Exception as exc:  # pragma: no cover - integration behavior
            last_error = exc
            time.sleep(delay_seconds)
    raise RuntimeError("Postgres did not become ready") from last_error


def initialize_database() -> None:
    wait_for_database()
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    with connect() as connection:
        connection.execute(schema)


def database_is_healthy() -> bool:
    try:
        with connect() as connection:
            connection.execute("SELECT 1")
        return True
    except Exception:
        return False


def _serialize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    serialized: dict[str, Any] = {}
    for key, value in row.items():
        serialized[key] = value.isoformat() if hasattr(value, "isoformat") else value
    return serialized


def create_or_get_job(
    *,
    text: str,
    max_attempts: int,
    simulate_failures: int,
    idempotency_key: str | None,
) -> tuple[dict[str, Any], bool]:
    job_id = uuid4()
    effective_key = idempotency_key.strip() if idempotency_key else str(job_id)
    payload = {"text": text, "simulate_failures": simulate_failures}

    with connect() as connection:
        inserted = connection.execute(
            """
            INSERT INTO background_jobs (
                id, idempotency_key, payload, status, max_attempts
            ) VALUES (%s, %s, %s, 'queued', %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING *
            """,
            (job_id, effective_key, Jsonb(payload), max_attempts),
        ).fetchone()

        if inserted:
            return _serialize_row(inserted) or {}, False

        existing = connection.execute(
            "SELECT * FROM background_jobs WHERE idempotency_key = %s",
            (effective_key,),
        ).fetchone()
        if existing is None:
            raise RuntimeError("Idempotency lookup failed")
        return _serialize_row(existing) or {}, True


def get_job(job_id: str) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM background_jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
    return _serialize_row(row)


def claim_next_job(worker_id: str) -> dict[str, Any] | None:
    with connect() as connection:
        with connection.transaction():
            row = connection.execute(
                """
                WITH next_job AS (
                    SELECT id
                    FROM background_jobs
                    WHERE status IN ('queued', 'retrying')
                      AND available_at <= NOW()
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                UPDATE background_jobs AS jobs
                SET status = 'running',
                    attempts = jobs.attempts + 1,
                    worker_id = %s,
                    started_at = COALESCE(jobs.started_at, NOW()),
                    updated_at = NOW(),
                    error = NULL
                FROM next_job
                WHERE jobs.id = next_job.id
                RETURNING jobs.*
                """,
                (worker_id,),
            ).fetchone()
    return _serialize_row(row)


def mark_job_succeeded(job_id: str, result: dict[str, Any]) -> None:
    with connect() as connection:
        connection.execute(
            """
            UPDATE background_jobs
            SET status = 'succeeded', result = %s, error = NULL,
                completed_at = NOW(), updated_at = NOW()
            WHERE id = %s AND status = 'running'
            """,
            (Jsonb(result), job_id),
        )


def schedule_retry_or_fail(job: dict[str, Any], error_message: str) -> str:
    attempts = int(job["attempts"])
    max_attempts = int(job["max_attempts"])
    job_id = str(job["id"])

    if attempts < max_attempts:
        backoff_seconds = min(2**attempts, 8)
        with connect() as connection:
            connection.execute(
                """
                UPDATE background_jobs
                SET status = 'retrying', error = %s,
                    available_at = NOW() + (%s * INTERVAL '1 second'),
                    updated_at = NOW()
                WHERE id = %s
                """,
                (error_message, backoff_seconds, job_id),
            )
        return "retrying"

    with connect() as connection:
        with connection.transaction():
            connection.execute(
                """
                UPDATE background_jobs
                SET status = 'failed', error = %s,
                    completed_at = NOW(), updated_at = NOW()
                WHERE id = %s
                """,
                (error_message, job_id),
            )
            connection.execute(
                """
                INSERT INTO failed_job_alerts (job_id, message)
                VALUES (%s, %s)
                ON CONFLICT (job_id) DO NOTHING
                """,
                (job_id, error_message),
            )
    return "failed"


def recover_stale_jobs(stale_seconds: int) -> int:
    with connect() as connection:
        cursor = connection.execute(
            """
            UPDATE background_jobs
            SET status = 'retrying',
                error = 'Worker lease expired; job returned to queue',
                available_at = NOW(), updated_at = NOW(), worker_id = NULL
            WHERE status = 'running'
              AND updated_at < NOW() - (%s * INTERVAL '1 second')
            """,
            (stale_seconds,),
        )
        return cursor.rowcount


def list_alerts() -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute(
            """
            SELECT id, job_id, message, acknowledged, created_at, acknowledged_at
            FROM failed_job_alerts
            ORDER BY created_at DESC
            """
        ).fetchall()
    return [_serialize_row(row) or {} for row in rows]


def acknowledge_alert(alert_id: int) -> dict[str, Any] | None:
    with connect() as connection:
        row = connection.execute(
            """
            UPDATE failed_job_alerts
            SET acknowledged = TRUE, acknowledged_at = NOW()
            WHERE id = %s
            RETURNING id, job_id, message, acknowledged, created_at, acknowledged_at
            """,
            (alert_id,),
        ).fetchone()
    return _serialize_row(row)
