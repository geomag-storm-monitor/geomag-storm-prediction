"""Tests of the rows written to the archive. They need Spark; see apps/streaming/README.md."""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import SparkSession

from apps.streaming.src import archive, forecast

EXAMPLES = Path(__file__).parents[3] / "packages" / "contracts" / "examples"


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


class ArchiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = (SparkSession.builder.master("local[2]").appName("archive tests")
                     .config("spark.sql.session.timeZone", "UTC")
                     .config("spark.sql.shuffle.partitions", "2")
                     .config("spark.ui.enabled", "false").getOrCreate())

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def records(self, *values):
        """A table like the one Spark reads from Kafka: the value as bytes."""
        rows = [(None if value is None else bytearray(value, "utf-8"),) for value in values]
        return self.spark.createDataFrame(rows, "value BINARY")

    def test_invalid_messages_are_left_out(self):
        good = example("measurement_mag")
        rows = archive.archive_rows(self.records(
            "not json", None, json.dumps({**good, "kind": "dust"}),
            json.dumps({**good, "bz_gsm_nt": 10 ** 400}), json.dumps(good),
        )).collect()
        self.assertEqual([row.event_id for row in rows], [good["event_id"]])

    def test_archived_messages_keep_their_values_and_feed_the_forecast(self):
        batch = [example(name) for name in
                 ("measurement_mag", "measurement_plasma", "measurement_simulated_mag")]
        rows = archive.archive_rows(self.records(*map(json.dumps, batch)))
        with TemporaryDirectory() as folder:
            rows.write.partitionBy("date").parquet(f"{folder}/archive")
            stored = self.spark.read.parquet(f"{folder}/archive")
            found = {row.event_id: row.asDict() for row in stored.collect()}
            for message in batch:
                row = found[message["event_id"]]
                for field in ("schema_version", "kind", "source", "quality", "is_simulated", "run_id"):
                    self.assertEqual(row[field], message[field], field)
                for field in ("bz_gsm_nt", "speed_km_s", "density_cm3"):
                    self.assertEqual(row[field], message.get(field), field)
                self.assertEqual(str(row["date"]), message["measurement_time_utc"][:10])
            # The live example mag message was measured at 22:56 and received at 22:58.
            block = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
            inputs = forecast.input_measurements(stored, block)
            self.assertEqual(sorted(row.kind for row in inputs.collect()), ["mag", "plasma"])


if __name__ == "__main__":
    unittest.main()
