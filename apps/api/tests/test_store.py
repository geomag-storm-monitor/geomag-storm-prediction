"""Tests of measurement storage.

The database tests run only when PGPASSWORD is set. They work in their own PostgreSQL
schema, which is removed afterwards, so stored measurements are not touched.
"""

import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path

from apps.api.src import store

EXAMPLES = Path(__file__).parents[3] / "packages" / "contracts" / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


class InvalidMessageTest(unittest.TestCase):
    def test_an_invalid_message_does_not_reach_the_database(self):
        message = {**example("measurement_mag"), "kind": "dust"}
        with self.assertRaises(ValueError):
            store.save_measurement(None, message)  # None would fail if it were used


@unittest.skipUnless(os.environ.get("PGPASSWORD"), "set PGPASSWORD to run the database tests")
class DatabaseTest(unittest.TestCase):
    def setUp(self):
        import psycopg

        self.connection = psycopg.connect(
            host=os.environ.get("PGHOST", "127.0.0.1"),
            user=os.environ.get("PGUSER", "geomag"),
            dbname=os.environ.get("PGDATABASE", "geomag"),
            autocommit=True,
        )
        self.addCleanup(self.connection.close)
        self.connection.execute("DROP SCHEMA IF EXISTS store_test CASCADE")
        self.connection.execute("CREATE SCHEMA store_test")
        self.addCleanup(self.connection.execute, "DROP SCHEMA store_test CASCADE")
        self.connection.execute("SET search_path TO store_test")
        store.create_tables(self.connection)

    def rows(self, columns):
        return self.connection.execute(
            f"SELECT {columns} FROM measurements ORDER BY event_id"
        ).fetchall()

    def test_creating_the_tables_again_keeps_the_data(self):
        store.save_measurement(self.connection, example("measurement_mag"))
        store.create_tables(self.connection)
        self.assertEqual(len(self.rows("event_id")), 1)

    def test_each_kind_fills_only_its_values(self):
        for name in ("measurement_mag", "measurement_plasma", "measurement_simulated_mag"):
            self.assertTrue(store.save_measurement(self.connection, example(name)))
        stored = {row[0]: row[1:] for row in self.rows(
            "event_id, bz_gsm_nt, speed_km_s, density_cm3, is_simulated, run_id")}
        for name in ("measurement_mag", "measurement_plasma", "measurement_simulated_mag"):
            message = example(name)
            self.assertEqual(stored[message["event_id"]], tuple(
                message.get(column) for column in
                ("bz_gsm_nt", "speed_km_s", "density_cm3", "is_simulated", "run_id")
            ))

    def test_a_repeated_delivery_keeps_the_first_receipt_time(self):
        first = example("measurement_mag")
        later = {**first, "received_at_utc": "2026-12-08T09:00:00Z"}
        self.assertTrue(store.save_measurement(self.connection, first))
        self.assertFalse(store.save_measurement(self.connection, later))
        expected = datetime.strptime(first["received_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(self.rows("received_at_utc"), [(expected.replace(tzinfo=timezone.utc),)])

    def test_a_value_too_large_for_its_column_raises_data_error(self):
        import psycopg

        # The consumer skips a message on this error, so the connection must stay usable.
        with self.assertRaises(psycopg.DataError):
            store.save_measurement(self.connection, {**example("measurement_mag"), "quality": 10 ** 12})
        self.assertTrue(store.save_measurement(self.connection, example("measurement_mag")))


if __name__ == "__main__":
    unittest.main()
