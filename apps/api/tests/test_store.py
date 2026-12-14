"""Tests of measurement and forecast storage."""

import unittest
from datetime import datetime, timezone

from apps.api.src import store
from apps.api.tests.support import DatabaseTestCase, example


class InvalidMessageTest(unittest.TestCase):
    def test_an_invalid_message_does_not_reach_the_database(self):
        message = {**example("measurement_mag"), "kind": "dust"}
        with self.assertRaises(ValueError):
            store.save_measurement(None, message)  # None would fail if it were used

    def test_an_invalid_forecast_does_not_reach_the_database(self):
        message = {**example("forecast"), "probability_g1_plus": 2}
        with self.assertRaises(ValueError):
            store.save_forecast(None, message)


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
            "event_id, bz_gsm_nt, by_gsm_nt, speed_km_s, density_cm3, is_simulated, run_id")}
        for name in ("measurement_mag", "measurement_plasma", "measurement_simulated_mag"):
            message = example(name)
            self.assertEqual(stored[message["event_id"]], tuple(
                message.get(column) for column in
                ("bz_gsm_nt", "by_gsm_nt", "speed_km_s", "density_cm3", "is_simulated", "run_id")
            ))

    def test_a_message_without_by_is_stored_with_null(self):
        old = {key: value for key, value in example("measurement_mag").items() if key != "by_gsm_nt"}
        self.assertTrue(store.save_measurement(self.connection, old))
        self.assertEqual(self.rows("by_gsm_nt"), [(None,)])

    def test_a_table_from_before_by_gets_the_column(self):
        self.connection.execute("DROP TABLE measurements")
        self.connection.execute(store.SCHEMA.read_text(encoding="utf-8").split("ALTER TABLE")[0])
        self.connection.execute(
            "INSERT INTO measurements (event_id, schema_version, kind, measurement_time_utc, "
            "received_at_utc, source, bz_gsm_nt, is_simulated) VALUES ('old', 'measurement-v1', "
            "'mag', now(), now(), 'SOLAR1', 1.0, false)")
        store.create_tables(self.connection)
        store.create_tables(self.connection)  # a second run changes nothing
        self.assertEqual(self.rows("event_id, by_gsm_nt"), [("old", None)])
        with self.assertRaises(Exception):  # By belongs only to magnetic field rows
            self.connection.execute(
                "INSERT INTO measurements (event_id, schema_version, kind, measurement_time_utc, "
                "received_at_utc, source, by_gsm_nt, is_simulated) VALUES ('p', 'measurement-v1', "
                "'plasma', now(), now(), 'SOLAR1', 1.0, false)")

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


class ForecastDatabaseTest(DatabaseTestCase):
    def rows(self, columns):
        return self.connection.execute(
            f"SELECT {columns} FROM forecasts ORDER BY event_id"
        ).fetchall()

    def test_every_kind_of_forecast_is_stored_unchanged(self):
        columns = ("status", "probability_g1_plus", "threshold", "above_threshold",
                   "features", "sources", "is_simulated", "run_id")
        names = ("forecast", "forecast_above_threshold", "forecast_insufficient_data",
                 "forecast_simulated", "forecast_kp_g1_v3")
        for name in names:
            self.assertTrue(store.save_forecast(self.connection, example(name)))
        stored = {row[0]: row[1:] for row in self.rows("event_id, " + ", ".join(columns))}
        self.assertEqual(len(stored), len(names))
        for name in names:
            message = example(name)
            self.assertEqual(stored[message["event_id"]],
                             tuple(message[column] for column in columns), name)

    def test_a_forecast_without_sources_is_stored(self):
        message = {**example("forecast_insufficient_data"), "sources": []}
        self.assertTrue(store.save_forecast(self.connection, message))
        self.assertEqual(self.rows("sources"), [([],)])

    def test_a_repeated_publication_keeps_the_first_forecast(self):
        first = example("forecast")
        later = {**first, "issued_at_utc": "2026-12-08T01:00:00Z"}
        self.assertTrue(store.save_forecast(self.connection, first))
        self.assertFalse(store.save_forecast(self.connection, later))
        expected = datetime.strptime(first["issued_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(self.rows("issued_at_utc"), [(expected.replace(tzinfo=timezone.utc),)])


if __name__ == "__main__":
    unittest.main()
