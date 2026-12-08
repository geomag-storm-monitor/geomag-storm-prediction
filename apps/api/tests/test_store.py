"""Tests of measurement storage."""

import unittest
from datetime import datetime, timezone

from apps.api.src import store
from apps.api.tests.support import DatabaseTestCase, example


class InvalidMessageTest(unittest.TestCase):
    def test_an_invalid_message_does_not_reach_the_database(self):
        message = {**example("measurement_mag"), "kind": "dust"}
        with self.assertRaises(ValueError):
            store.save_measurement(None, message)  # None would fail if it were used


class DatabaseTest(DatabaseTestCase):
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
