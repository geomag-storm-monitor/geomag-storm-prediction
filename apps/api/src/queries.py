"""Read stored measurements and forecasts back as their messages.

Without a run_id only real data is returned, with it only that simulation run.
The functions take an open psycopg connection.
"""

from datetime import timezone

from psycopg.rows import dict_row

from packages.contracts.src import messages

# IS NOT DISTINCT FROM also matches NULL with NULL, which is the run_id of real data.
SELECT_MEASUREMENTS = """
SELECT * FROM measurements
WHERE kind = %(kind)s AND run_id IS NOT DISTINCT FROM %(run_id)s
"""
IN_WINDOW = SELECT_MEASUREMENTS + """
  AND measurement_time_utc >= %(start)s AND measurement_time_utc < %(end)s
ORDER BY measurement_time_utc, received_at_utc
"""
NEWEST = SELECT_MEASUREMENTS + """
ORDER BY measurement_time_utc DESC, received_at_utc DESC
LIMIT 1
"""
# One forecast per block: if two model versions forecast a block, the one issued last.
FORECASTS = """
SELECT DISTINCT ON (forecast_time_utc) * FROM forecasts
WHERE run_id IS NOT DISTINCT FROM %(run_id)s
ORDER BY forecast_time_utc DESC, issued_at_utc DESC
LIMIT %(limit)s
"""


def measurements_between(connection, kind, start, end, run_id=None):
    """Return the messages measured in [start, end), oldest first. The times carry a time zone."""
    return _read(connection, IN_WINDOW, {"kind": kind, "run_id": run_id, "start": start, "end": end})


def latest_measurement(connection, kind, run_id=None):
    """Return the message with the newest measurement time, or None."""
    found = _read(connection, NEWEST, {"kind": kind, "run_id": run_id})
    return found[0] if found else None


def latest_forecasts(connection, limit, run_id=None):
    """Return the forecasts of at most limit blocks, newest block first."""
    return _read(connection, FORECASTS, {"limit": limit, "run_id": run_id}, _to_forecast)


def _read(connection, query, parameters, convert=None):
    rows = connection.cursor(row_factory=dict_row).execute(query, parameters).fetchall()
    return [(convert or _to_message)(row) for row in rows]


def _to_message(row):
    # A row has a column for every value; a message carries only those of its kind.
    fields = (*messages.MEASUREMENT_FIELDS, *messages.VALUE_FIELDS[row["kind"]])
    message = {field: row[field] for field in fields}
    for field in ("measurement_time_utc", "received_at_utc"):
        message[field] = _utc_text(message[field])
    return message


def _to_forecast(row):
    message = {field: row[field] for field in messages.FORECAST_FIELDS}
    for field in ("forecast_time_utc", "target_end_utc", "issued_at_utc"):
        message[field] = _utc_text(message[field])
    return message


def _utc_text(time):
    return time.astimezone(timezone.utc).strftime(messages.TIME_FORMAT)
