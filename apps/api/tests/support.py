"""Shared helpers of the backend tests.

Database tests run only when PGPASSWORD is set. They work in their own PostgreSQL schema,
which is removed afterwards, so stored measurements are not touched.
"""

import json
import os
import unittest
from pathlib import Path

from apps.api.src import store

EXAMPLES = Path(__file__).parents[3] / "packages" / "contracts" / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


@unittest.skipUnless(os.environ.get("PGPASSWORD"), "set PGPASSWORD to run the database tests")
class DatabaseTestCase(unittest.TestCase):
    """Give each test an open connection to an empty measurements table."""

    def setUp(self):
        import psycopg

        self.connection = psycopg.connect(
            host=os.environ.get("PGHOST", "127.0.0.1"),
            user=os.environ.get("PGUSER", "geomag"),
            dbname=os.environ.get("PGDATABASE", "geomag"),
            autocommit=True,
        )
        self.addCleanup(self.connection.close)
        self.connection.execute("DROP SCHEMA IF EXISTS api_test CASCADE")
        self.connection.execute("CREATE SCHEMA api_test")
        self.addCleanup(self.connection.execute, "DROP SCHEMA api_test CASCADE")
        self.connection.execute("SET search_path TO api_test")
        store.create_tables(self.connection)
