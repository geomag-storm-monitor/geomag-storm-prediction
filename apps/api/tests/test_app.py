"""Tests of the HTTP API."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from fastapi.testclient import TestClient

from apps.api.src import app as api, store
from apps.api.tests.support import EXAMPLES, DatabaseTestCase, example
from packages.contracts.src import messages

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
PATHS = ("/api/v1/measurements", "/api/v1/measurements/latest", "/api/v1/forecasts")


def mag(time):
    measured = f"2026-12-08T{time}Z"
    return {
        **example("measurement_mag"),
        "event_id": messages.measurement_event_id("SOLAR1", "mag", measured),
        "measurement_time_utc": measured,
    }


def block(hour, model="kp-g1-v1", issued_after=1, run_id=None, day=8):
    """A forecast for the block starting at this hour of a day in December 2026."""
    start = datetime(2026, 12, day, hour, tzinfo=timezone.utc)
    text = start.strftime(messages.TIME_FORMAT)
    return {
        **example("forecast_simulated" if run_id else "forecast"),
        "event_id": messages.forecast_event_id(model, text, run_id),
        "forecast_time_utc": text,
        "target_end_utc": (start + timedelta(hours=3)).strftime(messages.TIME_FORMAT),
        "issued_at_utc": (start + timedelta(minutes=issued_after)).strftime(messages.TIME_FORMAT),
        "model_version": model,
        "run_id": run_id,
    }


def contract(name):
    return json.loads((EXAMPLES / "api" / f"{name}.json").read_text(encoding="utf-8"))


def use(case, connection):
    """Let the API use this connection and the fixed time, for one test."""
    api.app.dependency_overrides[api.database] = lambda: connection
    api.app.dependency_overrides[api.current_time] = lambda: NOW
    case.addCleanup(api.app.dependency_overrides.clear)
    return TestClient(api.app)


class ErrorTest(unittest.TestCase):
    def test_invalid_parameters_give_422(self):
        client = use(self, None)  # None would fail if the database were used
        for query in (
            "hours=0", "hours=25", "hours=two", "run_id=", "run_id=a:b", "run_id=%00",
            "end_utc=2026-12-08T10:00:00", "end_utc=2026-13-01T00:00:00Z",
            "end_utc=0001-01-01T00:00:00Z",
        ):
            with self.subTest(query):
                self.assertEqual(client.get(f"{PATHS[0]}?{query}").status_code, 422)
        for query in ("limit=0", "limit=101", "limit=all", "run_id=a:b"):
            with self.subTest(query):
                self.assertEqual(client.get(f"{PATHS[2]}?{query}").status_code, 422)

    def test_an_unreachable_database_gives_503(self):
        client = TestClient(api.app)
        with mock.patch.dict(os.environ, {"PGHOST": "127.0.0.1", "PGPORT": "1"}):
            for path in PATHS:
                with self.subTest(path):
                    self.assertEqual(client.get(path).status_code, 503)


class ResponseTest(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.client = use(self, self.connection)

    def save(self, *batch):
        for message in batch:
            store.save_measurement(self.connection, message)

    def get(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_the_default_window_is_the_last_three_hours(self):
        self.save(mag("11:59:00"), mag("08:59:00"), mag("09:00:00"), mag("12:00:00"))
        body = self.get(PATHS[0])
        self.assertEqual(body.keys(), contract("measurements").keys())
        self.assertEqual(body["generated_at_utc"], "2026-12-08T12:00:00Z")
        self.assertEqual(body["mag"], [mag("09:00:00"), mag("11:59:00")])
        self.assertEqual(body["plasma"], [])

    def test_hours_and_end_utc_move_the_window(self):
        self.save(mag("08:00:00"), mag("09:00:00"), mag("10:00:00"))
        body = self.get(f"{PATHS[0]}?hours=1&end_utc=2026-12-08T10:00:00Z")
        self.assertEqual(body["mag"], [mag("09:00:00")])

    def test_only_the_requested_run_is_returned(self):
        simulated = example("measurement_simulated_mag")
        self.save(mag("11:00:00"), simulated)
        body = self.get(f"{PATHS[1]}?run_id={simulated['run_id']}")
        self.assertEqual(body["mag"]["measurement"], simulated)
        self.assertEqual(self.get(PATHS[1])["mag"]["measurement"], mag("11:00:00"))

    def test_data_is_stale_only_after_ten_minutes(self):
        for time, stale in (("11:49:59", True), ("11:50:00", False)):
            with self.subTest(time):
                self.connection.execute("DELETE FROM measurements")
                self.save(mag(time))
                self.assertIs(self.get(PATHS[1])["mag"]["is_stale"], stale)

    def test_a_missing_measurement_is_null_and_stale(self):
        body = self.get(PATHS[1])
        self.assertEqual(body.keys(), contract("measurements_latest").keys())
        self.assertEqual(body["stale_after_seconds"], 600)
        self.assertEqual(body["plasma"], {"measurement": None, "is_stale": True})

    def save_forecasts(self, *batch):
        for message in batch:
            store.save_forecast(self.connection, message)

    def test_forecasts_come_newest_first_and_only_the_open_block_is_current(self):
        self.save_forecasts(block(6), block(12), block(9))
        body = self.get(PATHS[2])
        self.assertEqual(body.keys(), contract("forecasts").keys())
        # At 12:00 the 09:00 block has just ended and the 12:00 block has begun.
        self.assertEqual(body["forecasts"], [
            {**block(12), "is_current": True},
            {**block(9), "is_current": False},
            {**block(6), "is_current": False},
        ])

    def test_limit_counts_blocks(self):
        self.save_forecasts(block(6), block(9), block(9, model="newer", issued_after=2), block(12))
        found = self.get(f"{PATHS[2]}?limit=2")["forecasts"]
        self.assertEqual([(f["forecast_time_utc"][11:13], f["model_version"]) for f in found],
                         [("12", "kp-g1-v1"), ("09", "newer")])

    def test_the_default_limit_is_eight_blocks(self):
        self.save_forecasts(block(21, day=7), *(block(hour) for hour in range(0, 24, 3)))
        self.assertEqual(len(self.get(PATHS[2])["forecasts"]), 8)
        self.assertEqual(len(self.get(f"{PATHS[2]}?limit=100")["forecasts"]), 9)

    def test_forecasts_of_a_run_are_separate(self):
        simulated = block(9, run_id="demo")
        self.save_forecasts(block(12), simulated)
        found = self.get(f"{PATHS[2]}?run_id=demo")["forecasts"]
        self.assertEqual(found, [{**simulated, "is_current": False}])
        self.assertEqual(len(self.get(PATHS[2])["forecasts"]), 1)

    def test_no_forecast_gives_an_empty_list(self):
        self.assertEqual(self.get(PATHS[2])["forecasts"], [])

    def test_a_missing_table_gives_503(self):
        self.connection.execute("DROP TABLE measurements, forecasts")
        for path in PATHS:
            with self.subTest(path):
                self.assertEqual(self.client.get(path).status_code, 503)


if __name__ == "__main__":
    unittest.main()
