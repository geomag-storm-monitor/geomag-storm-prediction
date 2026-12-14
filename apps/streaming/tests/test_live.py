"""Tests of when a block's forecast is published. They need Spark; see apps/streaming/README.md."""

import json
import unittest
from datetime import timedelta
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession

from apps.simulator.src import simulate
from apps.streaming.src import archive, live
from apps.streaming.tests.test_forecast_v3 import START, full_block, mag, plasma
from apps.streaming.tests.test_forecast_v4 import tiny_model

MINUTE = timedelta(minutes=1)


class LiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("live tests")
                     .config("spark.sql.session.timeZone", "UTC")
                     .config("spark.sql.shuffle.partitions", "2")
                     .config("spark.ui.enabled", "false").getOrCreate())
        cls.model, cls.selection = tiny_model(cls.spark)

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = f"{folder.name}/archive"
        self.sent = []

    def store(self, *batch):
        rows = [(bytearray(json.dumps(m), "utf-8"),) for m in batch]
        records = self.spark.createDataFrame(rows, "value BINARY")
        archive.archive_rows(records).write.mode("append").partitionBy("date").parquet(self.path)

    def forecasts(self, started_at=START - timedelta(hours=1), publish=None):
        return live.BlockForecasts(self.spark, self.model, self.selection, self.path,
                                   publish or self.sent.append, started_at)

    def runs(self, publish=None):
        return live.RunForecasts(self.spark, self.model, self.selection, self.path,
                                 publish or self.sent.append)

    def test_the_block_of_a_time(self):
        self.assertEqual(live.current_block(START), START)
        self.assertEqual(live.current_block(START + 179 * MINUTE), START)
        self.assertEqual(live.current_block(START - MINUTE), START - timedelta(hours=3))

    def test_waits_for_a_later_receipt_and_publishes_once_per_block(self):
        forecasts = self.forecasts()
        self.store(*full_block())  # the last minute is received at the block start, not after it
        self.assertIsNone(forecasts.publish_due(START + MINUTE))
        self.store(mag(1, -40.0, received_after=5))  # a repeat received late: it proves completeness only
        message = forecasts.publish_due(START + 5 * MINUTE)
        self.assertEqual((message["status"], message["features"]["bz_minutes"]), ("forecast", 180))
        self.assertIsNone(forecasts.publish_due(START + 6 * MINUTE))
        self.assertEqual(self.sent, [message])
        next_block = START + timedelta(hours=3)
        self.assertIsNone(forecasts.publish_due(next_block + MINUTE))
        self.assertEqual(forecasts.publish_due(next_block + live.MAX_WAIT)["status"],
                         "insufficient_data")

    def test_without_data_the_wait_counts_from_a_late_start(self):
        started = START + timedelta(hours=1)
        forecasts = self.forecasts(started_at=started)
        self.assertIsNone(forecasts.publish_due(started + 14 * MINUTE))
        message = forecasts.publish_due(started + live.MAX_WAIT)
        self.assertEqual((message["status"], message["sources"]), ("insufficient_data", []))

    def test_a_failed_publication_is_tried_again(self):
        def refuse(message):
            raise RuntimeError("Kafka is down")

        self.store(*full_block(), mag(0))
        forecasts = self.forecasts(publish=refuse)
        with self.assertRaises(RuntimeError):
            forecasts.publish_due(START + 2 * MINUTE)
        forecasts.publish = self.sent.append
        self.assertEqual(forecasts.publish_due(START + 3 * MINUTE)["status"], "forecast")
        self.assertEqual(len(self.sent), 1)

    def test_a_complete_run_is_forecast_once_and_marked_as_simulated(self):
        runs = self.runs()
        self.store(*simulate.generate("storm", START, "demo"))
        [message] = runs.publish_due(START + 2 * MINUTE)
        self.assertEqual(
            (message["event_id"], message["forecast_time_utc"], message["status"], message["run_id"],
             message["is_simulated"], message["sources"]),
            ("test-model-v4:2026-12-08T12:00:00Z:demo", "2026-12-08T12:00:00Z", "forecast", "demo",
             True, ["simulator"]))
        self.assertEqual(message["features"]["bz_minutes"], 180)  # the marker minute is not an input
        self.assertEqual(runs.publish_due(START + 3 * MINUTE), [])
        self.assertEqual(self.sent, [message])

    def test_a_run_that_is_still_arriving_waits(self):
        batch = simulate.generate("quiet", START, "demo")
        runs = self.runs()
        for part in (batch[:2], batch[:100], batch[:-2]):  # the first minute, the middle, all but the last
            self.store(*part)
            self.assertEqual(runs.publish_due(START + 2 * MINUTE), [])
            self.spark.read.parquet(self.path)  # the archive is readable between parts
        self.store(*batch[-2:])
        self.assertEqual(len(runs.publish_due(START + 2 * MINUTE)), 1)

    def test_a_run_with_a_gap_has_no_probability(self):
        self.store(*simulate.generate("gap", START, "demo"))
        [message] = self.runs().publish_due(START + 2 * MINUTE)
        self.assertEqual((message["status"], message["probability_g1_plus"]), ("insufficient_data", None))

    def test_runs_and_real_data_do_not_mix(self):
        runs, blocks = self.runs(), self.forecasts()
        self.store(*simulate.generate("storm", START, "demo"))
        # Real data is checked on its own: a simulation run does not complete a real block.
        self.assertIsNone(blocks.publish_due(START + 5 * MINUTE))
        self.store(mag(5, -2.0), mag(0, -40.0), plasma(5))  # the minute 0 is after the window
        [message] = runs.publish_due(START + 5 * MINUTE)
        self.assertEqual(message["features"]["bz_minutes"], 180)  # only the run's values
        real = blocks.publish_due(START + 5 * MINUTE)
        self.assertEqual((real["run_id"], real["features"]["bz_minutes"]), (None, 1))
        self.assertAlmostEqual(real["features"]["ey_mean_mv_m"], 450.0 * 2.0 * 1e-3)  # minute 5 only

    def test_two_runs_are_forecast_separately(self):
        self.store(*simulate.generate("storm", START, "first"), *simulate.generate("quiet", START, "second"))
        found = {m["run_id"]: m for m in self.runs().publish_due(START + 2 * MINUTE)}
        self.assertEqual(sorted(found), ["first", "second"])
        # The storm couples far more energy than the quiet run.
        self.assertGreater(found["first"]["features"]["ey_mean_mv_m"],
                           5 * found["second"]["features"]["ey_mean_mv_m"])

    def test_old_runs_are_not_looked_for(self):
        self.store(*simulate.generate("quiet", START, "demo"))
        self.assertEqual(self.runs().publish_due(START + live.LOOKBACK + timedelta(days=1)), [])

    def test_a_failed_publication_of_a_run_is_tried_again(self):
        def refuse(message):
            raise RuntimeError("Kafka is down")

        self.store(*simulate.generate("quiet", START, "demo"))
        runs = self.runs(publish=refuse)
        with self.assertLogs("streaming", "ERROR"):
            self.assertEqual(runs.publish_due(START + 2 * MINUTE), [])
        runs.publish = self.sent.append
        self.assertEqual(len(runs.publish_due(START + 3 * MINUTE)), 1)

    def test_a_failing_part_does_not_stop_the_other(self):
        class Broken:
            def publish_due(self, now):
                raise RuntimeError("broken")

        self.store(*simulate.generate("quiet", START, "demo"))
        with self.assertLogs("streaming", "ERROR"):
            published = live.publish_all(Broken(), self.runs(), START + 2 * MINUTE)
        self.assertEqual([m["run_id"] for m in published], ["demo"])


if __name__ == "__main__":
    unittest.main()
