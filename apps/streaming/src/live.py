"""Run the streaming application: archive measurements and publish a forecast for each block.

The forecast of the block starting at t is computed once the archive holds a real measurement
received after t: Kafka keeps the collector's order, so everything received before is there too.
Without such a measurement it is computed MAX_WAIT later from what there is. Only the current
block is forecast, and a restart publishes it again with the same event_id.
"""

import json
import logging
import os
import signal
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession, functions as F

from apps.streaming.src import archive, forecast
from packages.contracts.src import messages
from packages.contracts.src.kp import BLOCK

MAX_WAIT = timedelta(minutes=15)
CHECK_SECONDS = 15
log = logging.getLogger("streaming")


def current_block(now):
    """Start of the 3-hour UTC block that contains now."""
    return now.replace(hour=now.hour - now.hour % 3, minute=0, second=0, microsecond=0)


def recent_measurements(spark, archive_path, block):
    """The archived measurements that can matter for the block."""
    try:
        stored = spark.read.parquet(archive_path)
    except AnalysisException:  # nothing has been archived yet
        return forecast.measurement_frame(spark, [])
    return stored.where(F.col("date") >= F.lit((block - BLOCK).date()))


def received_after(measurements, block):
    """Whether a real measurement received after the block started is there."""
    later = F.col("run_id").isNull() & (F.col("received_at_utc") > F.lit(block))
    return not measurements.where(later).isEmpty()


def publish_forecast(spark, bootstrap_servers, message):
    """Send the message with event_id as the key. Raise if Kafka does not confirm it."""
    row = [(message["event_id"], json.dumps(message))]
    (
        spark.createDataFrame(row, "key STRING, value STRING")
        .write.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap_servers)
        .option("kafka.request.timeout.ms", "5000")
        .option("kafka.delivery.timeout.ms", "10000")
        .option("kafka.max.block.ms", "10000")
        .option("topic", messages.FORECAST_TOPIC)
        .save()
    )


class BlockForecasts:
    """Publish one forecast of real data for each 3-hour block while the program runs."""

    def __init__(self, spark, model, selection, archive_path, publish, started_at):
        self.spark, self.model, self.selection = spark, model, selection
        self.archive_path, self.publish, self.started_at = archive_path, publish, started_at
        self.done = None  # start of the last published block

    def publish_due(self, now):
        """Publish the current block's forecast if it is due. Return the message or None."""
        block = current_block(now)
        if block == self.done:
            return None
        measurements = recent_measurements(self.spark, self.archive_path, block)
        # After a restart the wait counts from the start, so the stream can catch up first.
        if not received_after(measurements, block) and now < max(block, self.started_at) + MAX_WAIT:
            return None
        message = forecast.forecast_message(
            self.spark, self.model, self.selection, measurements, block, now)
        self.publish(message)
        self.done = block  # only after Kafka confirmed it
        return message


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("py4j").setLevel(logging.WARNING)
    model_path = Path(os.environ.get("MODEL_PATH", "models/kp-g1-v1"))
    if not (model_path / "selection.json").is_file():  # check before the slow Spark start
        raise SystemExit(f"No model in {model_path}. Build it with the ML flow, "
                         "see infrastructure/docker/README.md.")
    spark = (
        SparkSession.builder.appName("solar wind stream")
        .master(os.environ.get("SPARK_MASTER", "local[2]"))
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")  # progress bars clutter the log
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    servers = os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092")
    archive_path = os.environ.get("ARCHIVE_PATH", "data/archive/measurements")
    model, selection = forecast.load_model(model_path)
    query = archive.start_archive(
        spark, servers, archive_path,
        os.environ.get("CHECKPOINT_PATH", "checkpoints/measurement-archive"),
        os.environ.get("TRIGGER", "1 minute"),
    )
    log.info("archiving %s to %s", messages.MEASUREMENT_TOPIC, archive_path)
    forecasts = BlockForecasts(
        spark, model, selection, archive_path,
        lambda message: publish_forecast(spark, servers, message),
        datetime.now(timezone.utc),
    )
    # PySpark's own Ctrl+C handler fails while the program waits, so only note the request.
    stop_requests = []
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop_requests.append(True))
    reported, next_check = None, 0.0
    try:
        while not stop_requests and not query.awaitTermination(1):
            progress = query.lastProgress
            if progress and progress["numInputRows"] and progress["batchId"] != reported:
                reported = progress["batchId"]
                log.info("batch %d: read %d messages", reported, progress["numInputRows"])
            if time.monotonic() < next_check:
                continue
            next_check = time.monotonic() + CHECK_SECONDS
            try:
                message = forecasts.publish_due(datetime.now(timezone.utc))
            except Exception:  # archiving goes on; the next check tries again
                log.exception("forecast failed")
                continue
            if message:
                log.info("published %s: %s, probability %s", message["event_id"],
                         message["status"], message["probability_g1_plus"])
        query.stop()
        log.info("stopped")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
