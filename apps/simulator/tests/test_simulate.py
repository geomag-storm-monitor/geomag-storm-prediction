"""Tests of the simulator. They need only Python; Kafka is replaced."""

import json
import unittest
from datetime import datetime, timezone

from apps.simulator.src import simulate
from packages.contracts.src import messages

BLOCK = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class FakeProducer:
    def __init__(self, error=None, unsent=0):
        self.error, self.unsent, self.sent = error, unsent, []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, json.loads(value)))
        on_delivery(self.error, None)

    def flush(self, timeout):
        return self.unsent


def times(batch, kind="mag"):
    return [m["measurement_time_utc"][11:16] for m in batch if m["kind"] == kind]


class GenerateTest(unittest.TestCase):
    def test_the_same_arguments_give_the_same_run(self):
        first = simulate.generate("storm", BLOCK, "demo")
        self.assertEqual(first, simulate.generate("storm", BLOCK, "demo"))
        self.assertNotEqual(first, simulate.generate("storm", BLOCK, "demo", seed=1))

    def test_every_message_is_a_marked_simulation(self):
        for scenario in simulate.SCENARIOS:
            for message in simulate.generate(scenario, BLOCK, "demo"):
                messages.validate_measurement(message)
                self.assertEqual(
                    (message["is_simulated"], message["run_id"], message["source"], message["quality"]),
                    (True, "demo", "simulator", None))

    def test_a_run_covers_the_window_and_the_first_minute_of_the_block(self):
        batch = simulate.generate("quiet", BLOCK, "demo")
        for kind in ("mag", "plasma"):
            found = times(batch, kind)
            self.assertEqual((len(found), found[0], found[-1]), (181, "09:00", "12:00"))
        # Only the last pair arrives after the block started, and it is published last.
        late = [m["received_at_utc"] > "2026-12-08T12:00:00Z" for m in batch]
        self.assertEqual(late, [False] * 360 + [True] * 2)

    def test_the_gap_stops_the_data_before_the_block(self):
        found = times(simulate.generate("gap", BLOCK, "demo"))
        self.assertEqual((len(found), found[-2], found[-1]), (91, "10:29", "12:00"))

    def test_a_storm_has_a_southward_field_and_fast_wind(self):
        batch = simulate.generate("storm", BLOCK, "demo")
        self.assertTrue(all(m["bz_gsm_nt"] < -5 for m in batch if m["kind"] == "mag"))
        self.assertTrue(all(m["speed_km_s"] > 550 for m in batch if m["kind"] == "plasma"))

    def test_every_magnetic_field_message_has_bz_and_by(self):
        for scenario in simulate.SCENARIOS:
            for message in simulate.generate(scenario, BLOCK, "demo"):
                if message["kind"] == "mag":
                    self.assertIsInstance(message["bz_gsm_nt"], float)
                    self.assertIsInstance(message["by_gsm_nt"], float)

    def test_a_run_id_with_a_colon_is_rejected(self):
        with self.assertRaises(ValueError):
            simulate.generate("quiet", BLOCK, "a:b")


class PublishTest(unittest.TestCase):
    def test_messages_keep_their_order_and_key(self):
        batch = simulate.generate("quiet", BLOCK, "demo")
        producer = FakeProducer()
        simulate.publish(batch, producer)
        self.assertEqual(producer.sent,
                         [(messages.MEASUREMENT_TOPIC, m["event_id"], m) for m in batch])

    def test_unconfirmed_messages_are_an_error(self):
        batch = simulate.generate("quiet", BLOCK, "demo")[:2]
        for producer in (FakeProducer(error="broker down"), FakeProducer(unsent=1)):
            with self.assertRaises(RuntimeError):
                simulate.publish(batch, producer)


if __name__ == "__main__":
    unittest.main()
