"""Tests of when a block's forecast is published. They need Spark; see apps/streaming/README.md."""

import json
import unittest
from datetime import timedelta
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession

from apps.streaming.src import archive, live
from apps.streaming.tests.test_forecast import START, mag, plasma, tiny_model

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

    def test_the_block_of_a_time(self):
        self.assertEqual(live.current_block(START), START)
        self.assertEqual(live.current_block(START + 179 * MINUTE), START)
        self.assertEqual(live.current_block(START - MINUTE), START - timedelta(hours=3))

    def test_waits_for_a_later_receipt_and_publishes_once_per_block(self):
        forecasts = self.forecasts()
        self.store(mag(5), plasma(5))
        self.assertIsNone(forecasts.publish_due(START + MINUTE))
        self.store(mag(1, -40.0, received_after=5))  # arrives late, so it proves completeness only
        message = forecasts.publish_due(START + 5 * MINUTE)
        self.assertEqual((message["status"], message["features"]["bz_min_nt"]), ("forecast", -3.0))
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

        self.store(mag(5), mag(0))
        forecasts = self.forecasts(publish=refuse)
        with self.assertRaises(RuntimeError):
            forecasts.publish_due(START + 2 * MINUTE)
        forecasts.publish = self.sent.append
        self.assertEqual(forecasts.publish_due(START + 3 * MINUTE)["status"], "forecast")
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
