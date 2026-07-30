from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response, status

from database import (
    acknowledge_alert,
    create_or_get_job,
    database_is_healthy,
    get_job,
    initialize_database,
    list_alerts,
)
from models import JobCreate


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="FlyRank Background Jobs API",
    version="1.0.0",
    description=(
        "A FastAPI + Postgres queue/worker example. POST /jobs responds with 202, "
        "a separate worker performs the slow operation, and GET /jobs/{id} reports status."
    ),
    lifespan=lifespan,
)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "name": "FlyRank Background Jobs API",
        "docs": "/docs",
        "submit_job": "POST /jobs",
        "job_status": "GET /jobs/{job_id}",
    }


@app.get("/health")
def health() -> dict[str, str]:
    if not database_is_healthy():
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"status": "ok", "database": "connected"}


@app.post("/jobs", status_code=status.HTTP_202_ACCEPTED)
def submit_job(
    request: JobCreate,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, object]:
    job, reused = create_or_get_job(
        text=request.text,
        max_attempts=request.max_attempts,
        simulate_failures=request.simulate_failures,
        idempotency_key=idempotency_key,
    )
    response.headers["Location"] = f"/jobs/{job['id']}"
    return {
        "job_id": str(job["id"]),
        "status": job["status"],
        "status_url": f"/jobs/{job['id']}",
        "idempotency_key": job["idempotency_key"],
        "reused": reused,
    }


@app.get("/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, object]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/alerts")
def failed_job_alerts() -> dict[str, object]:
    alerts = list_alerts()
    return {"count": len(alerts), "alerts": alerts}


@app.post("/alerts/{alert_id}/acknowledge")
def mark_alert_acknowledged(alert_id: int) -> dict[str, object]:
    alert = acknowledge_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    return alert
