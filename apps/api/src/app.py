"""HTTP API for the stored measurements and forecasts, as described in packages/contracts/api.md."""

from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from apps.api.src import queries, store
from packages.contracts.src import messages

STALE_AFTER = timedelta(seconds=600)
# A run_id has no ':' by contract, and PostgreSQL text cannot hold the NUL character.
RUN_ID = Query(None, pattern=r"^[^:\x00]+$")

app = FastAPI(title="Solar wind API")


def current_time():
    """The server time of a response, in whole seconds like the contract's times."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def database():
    """Open a connection for one request and close it afterwards."""
    with store.connect(connect_timeout=3) as connection:
        yield connection


# No connection, a lost one, or a table that the consumer has not created yet.
@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg.errors.UndefinedTable)
def storage_unavailable(request, error):
    return JSONResponse(status_code=503, content={"detail": "storage unavailable"})


@app.get("/api/v1/measurements")
def measurements(
    hours: int = Query(3, ge=1, le=24),
    end_utc: str | None = None,
    run_id: str | None = RUN_ID,
    connection=Depends(database),
    now: datetime = Depends(current_time),
):
    try:
        end = now if end_utc is None else _parse_time(end_utc)
        start = end - timedelta(hours=hours)
    except (ValueError, OverflowError):
        raise HTTPException(422, "end_utc must be a UTC time like 2026-01-01T00:00:00Z")
    body = {"generated_at_utc": now.strftime(messages.TIME_FORMAT)}
    for kind in messages.VALUE_FIELDS:  # "mag" and "plasma"
        body[kind] = queries.measurements_between(connection, kind, start, end, run_id)
    return body


@app.get("/api/v1/measurements/latest")
def latest_measurements(
    run_id: str | None = RUN_ID,
    connection=Depends(database),
    now: datetime = Depends(current_time),
):
    body = {
        "generated_at_utc": now.strftime(messages.TIME_FORMAT),
        "stale_after_seconds": int(STALE_AFTER.total_seconds()),
    }
    for kind in messages.VALUE_FIELDS:
        message = queries.latest_measurement(connection, kind, run_id)
        is_stale = message is None or now - _parse_time(message["measurement_time_utc"]) > STALE_AFTER
        body[kind] = {"measurement": message, "is_stale": is_stale}
    return body


@app.get("/api/v1/forecasts")
def forecasts(
    limit: int = Query(8, ge=1, le=100),
    run_id: str | None = RUN_ID,
    connection=Depends(database),
    now: datetime = Depends(current_time),
):
    found = queries.latest_forecasts(connection, limit, run_id)
    for forecast in found:
        # Still current while its block has not ended.
        forecast["is_current"] = now < _parse_time(forecast["target_end_utc"])
    return {"generated_at_utc": now.strftime(messages.TIME_FORMAT), "forecasts": found}


def _parse_time(text):
    return datetime.strptime(text, messages.TIME_FORMAT).replace(tzinfo=timezone.utc)
