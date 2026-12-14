"""Store measurement and forecast messages in PostgreSQL.

The functions take an open psycopg connection in autocommit mode.
"""

import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from packages.contracts.src import messages

SCHEMA = Path(__file__).with_name("schema.sql")

# %(name)s is replaced by psycopg with the value of that name, safely quoted.
INSERT_MEASUREMENT = """
INSERT INTO measurements (
    event_id, schema_version, kind, measurement_time_utc, received_at_utc, source,
    quality, bz_gsm_nt, by_gsm_nt, speed_km_s, density_cm3, is_simulated, run_id
) VALUES (
    %(event_id)s, %(schema_version)s, %(kind)s, %(measurement_time_utc)s, %(received_at_utc)s,
    %(source)s, %(quality)s, %(bz_gsm_nt)s, %(by_gsm_nt)s, %(speed_km_s)s, %(density_cm3)s,
    %(is_simulated)s, %(run_id)s
)
ON CONFLICT (event_id) DO NOTHING
"""

INSERT_FORECAST = """
INSERT INTO forecasts (
    event_id, schema_version, forecast_time_utc, target_end_utc, issued_at_utc, status,
    probability_g1_plus, threshold, above_threshold, model_version, feature_version,
    features, sources, is_simulated, run_id
) VALUES (
    %(event_id)s, %(schema_version)s, %(forecast_time_utc)s, %(target_end_utc)s,
    %(issued_at_utc)s, %(status)s, %(probability_g1_plus)s, %(threshold)s, %(above_threshold)s,
    %(model_version)s, %(feature_version)s, %(features)s, %(sources)s, %(is_simulated)s,
    %(run_id)s
)
ON CONFLICT (event_id) DO NOTHING
"""


def connect(**options):
    """Open a connection in autocommit mode. psycopg reads PGPASSWORD by itself."""
    return psycopg.connect(
        host=os.environ.get("PGHOST", "127.0.0.1"),
        user=os.environ.get("PGUSER", "geomag"),
        dbname=os.environ.get("PGDATABASE", "geomag"),
        autocommit=True,
        **options,
    )


def create_tables(connection):
    """Create the tables that do not exist yet."""
    connection.execute(SCHEMA.read_text(encoding="utf-8"))


def save_measurement(connection, message):
    """Insert one message. Return False if its event_id is already stored.

    Raise ValueError, without touching the database, for a message that breaks the contract.
    """
    messages.validate_measurement(message)
    # A message carries only the values of its kind; the other columns stay empty. A magnetic
    # field message written before By was added has no by_gsm_nt and stores NULL.
    row = {"bz_gsm_nt": None, "by_gsm_nt": None, "speed_km_s": None, "density_cm3": None, **message}
    return connection.execute(INSERT_MEASUREMENT, row).rowcount == 1


def save_forecast(connection, message):
    """Insert one forecast. Return False if its event_id is already stored.

    A repeated publication keeps the first forecast. Raise ValueError, without touching the
    database, for a message that breaks the contract.
    """
    messages.validate_forecast(message)
    row = {**message, "features": Jsonb(message["features"])}
    return connection.execute(INSERT_FORECAST, row).rowcount == 1
