"""Tests of the consumer step. They use a fake Kafka consumer and need no running services."""

import json
import unittest
from pathlib import Path
from unittest import mock

from apps.api.src import consumer, store
from packages.contracts.src import messages

EXAMPLES = Path(__file__).parents[3] / "packages" / "contracts" / "examples"
EXAMPLE = (EXAMPLES / "measurement_mag.json").read_bytes()
FORECAST = (EXAMPLES / "forecast.json").read_bytes()


class FakeRecord:
    def __init__(self, value=EXAMPLE, error=None, topic=messages.MEASUREMENT_TOPIC):
        self._value, self._error, self._topic = value, error, topic

    def topic(self):
        return self._topic

    def value(self):
        return self._value

    def error(self):
        return self._error

    def offset(self):
        return 7


class FakeConsumer:
    def __init__(self, record, events):
        self.record, self.events = record, events

    def poll(self, timeout):
        return self.record

    def commit(self, message, asynchronous):
        self.events.append("commit")


class StoreNextTest(unittest.TestCase):
    def handle(self, record, **save):
        """Run one step with a replaced save function. Return the outcome and the call order."""
        events = []

        def fake_save(connection, message):
            events.append("save")
            if "error" in save:
                raise save["error"]
            return save.get("added", True)

        with mock.patch.object(store, "save_measurement", fake_save):
            outcome = consumer.store_next(FakeConsumer(record, events), None)
        return outcome, events

    def test_the_offset_is_committed_after_saving(self):
        self.assertEqual(self.handle(FakeRecord()), ("stored", ["save", "commit"]))

    def test_a_repeated_delivery_is_committed(self):
        self.assertEqual(self.handle(FakeRecord(), added=False), ("duplicate", ["save", "commit"]))

    def test_a_database_failure_commits_nothing(self):
        events = []
        with mock.patch.object(store, "save_measurement", side_effect=OSError("database is down")):
            with self.assertRaises(OSError):
                consumer.store_next(FakeConsumer(FakeRecord(), events), None)
        self.assertEqual(events, [])

    def test_unusable_messages_are_skipped_and_committed(self):
        wrong_kind = json.dumps({**json.loads(EXAMPLE), "kind": "dust"}).encode()
        for value in (b"not json", b"\xff", None, wrong_kind):
            events = []
            with self.subTest(value=value), self.assertLogs("consumer", "WARNING"):
                # The real save function rejects these before it needs a connection.
                outcome = consumer.store_next(FakeConsumer(FakeRecord(value), events), None)
                self.assertEqual((outcome, events), ("rejected", ["commit"]))

    def test_each_topic_is_saved_with_its_own_function(self):
        for topic, value, expected in (
            (messages.MEASUREMENT_TOPIC, EXAMPLE, "save_measurement"),
            (messages.FORECAST_TOPIC, FORECAST, "save_forecast"),
        ):
            both = mock.patch.multiple(store, save_measurement=mock.DEFAULT, save_forecast=mock.DEFAULT)
            with self.subTest(topic=topic), both as saves:
                record = FakeRecord(value, topic=topic)
                self.assertEqual(consumer.store_next(FakeConsumer(record, []), None), "stored")
                self.assertEqual({name: save.called for name, save in saves.items()},
                                 {name: name == expected for name in saves})

    def test_an_unusable_forecast_is_skipped_and_committed(self):
        events = []
        record = FakeRecord(EXAMPLE, topic=messages.FORECAST_TOPIC)  # a measurement is no forecast
        with self.assertLogs("consumer", "WARNING"):
            outcome = consumer.store_next(FakeConsumer(record, events), None)
        self.assertEqual((outcome, events), ("rejected", ["commit"]))

    def test_nothing_is_committed_without_a_message(self):
        self.assertEqual(self.handle(None), (None, []))
        with self.assertLogs("consumer", "WARNING"):
            self.assertEqual(self.handle(FakeRecord(error="unknown topic")), (None, []))


if __name__ == "__main__":
    unittest.main()
