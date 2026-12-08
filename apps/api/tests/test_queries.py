"""Tests of reading stored measurements."""

import unittest
from datetime import datetime, timezone

from apps.api.src import queries, store
from apps.api.tests.support import DatabaseTestCase, example
from packages.contracts.src import messages


def utc(clock):
    return datetime.fromisoformat(f"2026-12-08T{clock}:00+00:00").astimezone(timezone.utc)


def mag(clock, run_id=None, received="23:00", source=None):
    source = source or (messages.SIMULATOR_SOURCE if run_id else "SOLAR1")
    measured = utc(clock).strftime(messages.TIME_FORMAT)
    return {
        **example("measurement_mag"),
        "event_id": messages.measurement_event_id(source, "mag", measured, run_id),
        "measurement_time_utc": measured,
        "received_at_utc": utc(received).strftime(messages.TIME_FORMAT),
        "source": source,
        "is_simulated": run_id is not None,
        "run_id": run_id,
    }


class QueryTest(DatabaseTestCase):
    def save(self, *batch):
        for message in batch:
            store.save_measurement(self.connection, message)

    def times(self, start, end, run_id=None):
        found = queries.measurements_between(self.connection, "mag", utc(start), utc(end), run_id)
        return [message["measurement_time_utc"][11:16] for message in found]

    def test_a_message_reads_back_unchanged(self):
        for name in ("measurement_mag", "measurement_plasma", "measurement_simulated_mag"):
            message = example(name)
            self.save(message)
            with self.subTest(name):
                self.assertEqual(
                    queries.latest_measurement(self.connection, message["kind"], message["run_id"]),
                    message,
                )

    def test_the_window_includes_its_start_and_excludes_its_end(self):
        self.save(mag("12:00"), mag("10:00"), mag("09:59"), mag("11:00"))
        self.assertEqual(self.times("10:00", "12:00"), ["10:00", "11:00"])

    def test_real_and_simulated_data_are_never_mixed(self):
        self.save(mag("10:00"), mag("10:01", run_id="demo"), mag("10:02", run_id="other"))
        self.assertEqual(self.times("09:00", "12:00"), ["10:00"])
        self.assertEqual(self.times("09:00", "12:00", "demo"), ["10:01"])
        self.assertEqual(self.times("09:00", "12:00", "unknown"), [])
        latest = queries.latest_measurement(self.connection, "mag")
        self.assertFalse(latest["is_simulated"])

    def test_latest_follows_the_measurement_time_not_the_receipt_time(self):
        self.save(mag("10:05", received="10:06"), mag("10:00", received="11:00"))
        latest = queries.latest_measurement(self.connection, "mag")
        self.assertEqual(latest["measurement_time_utc"], "2026-12-08T10:05:00Z")

    def test_nothing_stored_gives_no_measurement(self):
        self.save(mag("10:00"))
        self.assertIsNone(queries.latest_measurement(self.connection, "plasma"))

    def test_times_are_utc_whatever_the_database_session_uses(self):
        self.save(mag("10:00"))
        self.connection.execute("SET TIME ZONE 'Europe/Warsaw'")
        latest = queries.latest_measurement(self.connection, "mag")
        self.assertEqual(latest["measurement_time_utc"], "2026-12-08T10:00:00Z")


if __name__ == "__main__":
    unittest.main()
