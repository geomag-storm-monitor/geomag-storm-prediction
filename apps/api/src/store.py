"""Store measurement messages in PostgreSQL.

The functions take an open psycopg connection in autocommit mode.
"""

import os
from pathlib import Path

import psycopg

from packages.contracts.src import messages

SCHEMA = Path(__file__).with_name("schema.sql")

# %(name)s is replaced by psycopg with the value of that name, safely quoted.
INSERT_MEASUREMENT = """
INSERT INTO measurements (
    event_id, schema_version, kind, measurement_time_utc, received_at_utc, source,
    quality, bz_gsm_nt, speed_km_s, density_cm3, is_simulated, run_id
) VALUES (
    %(event_id)s, %(schema_version)s, %(kind)s, %(measurement_time_utc)s, %(received_at_utc)s,
    %(source)s, %(quality)s, %(bz_gsm_nt)s, %(speed_km_s)s, %(density_cm3)s, %(is_simulated)s,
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
    # A message carries only the values of its kind; the other columns stay empty.
    row = {"bz_gsm_nt": None, "speed_km_s": None, "density_cm3": None, **message}
    return connection.execute(INSERT_MEASUREMENT, row).rowcount == 1
