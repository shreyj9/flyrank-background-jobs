# FlyRank BE-06 — Your First Background Job

A production-style background-job example built with **Python**, **FastAPI**, **PostgreSQL**, and **Docker Compose**.

The API accepts slow work immediately, returns **HTTP 202 Accepted**, and stores a durable job record. A separate worker claims queued jobs from Postgres, performs the slow operation, retries transient failures, and records an alert when all attempts fail.

## Architecture

```text
Client
  │ POST /jobs
  ▼
FastAPI API ────── inserts queued job ──────► PostgreSQL
  │ 202 + status URL                              ▲
  │                                               │ claim with
  │ GET /jobs/{id}                                │ FOR UPDATE SKIP LOCKED
  ▼                                               │
Status/result                                Worker process
                                                  │
                                                  ├─ success → result
                                                  ├─ retry → retrying + backoff
                                                  └─ failure → alert record
```

## Professional safeguards

- **Fast acceptance:** `POST /jobs` returns `202` without doing slow work in the request.
- **Idempotency:** a repeated `Idempotency-Key` returns the original job instead of creating a duplicate.
- **Durability:** jobs, attempts, results, errors, and alerts live in Postgres.
- **Safe worker claiming:** workers claim one available row at a time with `FOR UPDATE SKIP LOCKED`.
- **Retries:** failures are retried with bounded exponential backoff.
- **Failure visibility:** exhausted jobs create records in `failed_job_alerts` and appear at `GET /alerts`.
- **Crash recovery:** stale `running` jobs return to the queue after their worker lease expires.
- **Idempotent operation:** text analysis is deterministic and has no external side effects.

## Endpoints

| Method | Endpoint | Purpose | Main status |
|---|---|---|---:|
| GET | `/health` | API and database health | 200 |
| POST | `/jobs` | Queue slow work | 202 |
| GET | `/jobs/{job_id}` | Read job status/result | 200 |
| GET | `/alerts` | List failed-job alerts | 200 |
| POST | `/alerts/{alert_id}/acknowledge` | Acknowledge an alert | 200 |
| GET | `/docs` | Swagger UI | 200 |

## Job states

```text
queued → running → succeeded
          │
          ├─ retrying → running
          │
          └─ failed → alert
```

## Run locally

Requirements: Docker Desktop and Docker Compose.

```bash
cp .env.example .env
docker compose up --build
```

Open:

- API: <http://localhost:8000>
- Swagger UI: <http://localhost:8000/docs>

Stop the stack while preserving the Postgres volume:

```bash
docker compose down
```

## Submit a job

```bash
curl -i -X POST http://localhost:8000/jobs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: document-123" \
  -d '{
    "text": "Background jobs let the request return before slow work finishes.",
    "max_attempts": 3
  }'
```

Example response:

```json
{
  "job_id": "0e71f6cb-e6c7-4e2a-8b6d-3cdeef44d22a",
  "status": "queued",
  "status_url": "/jobs/0e71f6cb-e6c7-4e2a-8b6d-3cdeef44d22a",
  "idempotency_key": "document-123",
  "reused": false
}
```

Poll the status URL:

```bash
curl http://localhost:8000/jobs/PASTE_JOB_ID
```

The status progresses through `queued`, `running`, and finally `succeeded` or `failed`.

## Demonstrate retries

The `simulate_failures` field exists only for deterministic assignment testing:

```bash
curl -i -X POST http://localhost:8000/jobs \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: retry-demo" \
  -d '{
    "text": "Fail twice, then succeed.",
    "simulate_failures": 2,
    "max_attempts": 3
  }'
```

That job succeeds on attempt 3. Setting `simulate_failures` higher than `max_attempts` produces a failed job and an alert.

## Full verification

With Docker Desktop running:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
./scripts/verify_stack.sh
```

The verification proves:

1. the endpoint returns `202` quickly;
2. duplicate idempotency keys return the same job;
3. the worker writes a structured result;
4. transient failures retry and eventually succeed;
5. permanent failures stop after the limit and create alerts;
6. unknown job IDs return `404`.

Generated evidence:

- `docs/background-jobs-proof.txt`
- `docs/worker-log-proof.txt`

## Project structure

```text
.
├── main.py                    # FastAPI routes
├── database.py                # durable queue and repository operations
├── worker.py                  # independent worker process
├── processor.py               # slow deterministic operation
├── models.py                  # request validation
├── sql/schema.sql             # jobs and alerts tables
├── scripts/
│   ├── test_background_jobs.py
│   └── verify_stack.sh
├── tests/test_processor.py
├── Dockerfile
├── compose.yaml
├── .env.example
└── requirements.txt
```

## Git stages

The repository history includes one meaningful commit per implementation stage, followed by a final verification evidence commit after the stack is run locally.
