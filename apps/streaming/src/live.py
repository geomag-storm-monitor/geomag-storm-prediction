"""Run the streaming application: archive measurements and publish a forecast for each block.

The forecast of the block starting at t is computed once the archive holds a real measurement
received after t: Kafka keeps the collector's order, so everything received before is there too.
Without such a measurement it is computed MAX_WAIT later from what there is. Only the current
block is forecast, and a restart publishes it again with the same event_id.

A simulation run (with a run_id) is forecast separately and never mixed with real data. It is
complete when its newest measurement starts a block and its oldest is 3 hours earlier; that
block is then forecast. Runs from the last day are published again after a restart.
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
LOOKBACK = timedelta(days=1)  # how far back simulation runs are looked for
CHECK_SECONDS = 15
log = logging.getLogger("streaming")


def current_block(now):
    """Start of the 3-hour UTC block that contains now."""
    return now.replace(hour=now.hour - now.hour % 3, minute=0, second=0, microsecond=0)


def archived_measurements(spark, archive_path, since):
    """The archived measurements of the days from since (a UTC time) on."""
    try:
        stored = spark.read.schema(archive.STORED_COLUMNS).parquet(archive_path)
    except AnalysisException:  # nothing has been archived yet
        return forecast.measurement_frame(spark, [])
    return stored.where(F.col("date") >= F.lit(since.date()))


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
        measurements = archived_measurements(self.spark, self.archive_path, block - BLOCK)
        # After a restart the wait counts from the start, so the stream can catch up first.
        if not received_after(measurements, block) and now < max(block, self.started_at) + MAX_WAIT:
            return None
        message = forecast.forecast_message(
            self.spark, self.model, self.selection, measurements, block, now)
        self.publish(message)
        self.done = block  # only after Kafka confirmed it
        return message


class RunForecasts:
    """Publish one forecast for each complete simulation run in the archive."""

    def __init__(self, spark, model, selection, archive_path, publish):
        self.spark, self.model, self.selection = spark, model, selection
        self.archive_path, self.publish = archive_path, publish
        self.done = set()  # (run_id, block) pairs that Kafka confirmed

    def publish_due(self, now):
        """Publish the forecast of every run that is complete. Return the messages."""
        stored = archived_measurements(self.spark, self.archive_path, now - LOOKBACK)
        times = F.col("measurement_time_utc").cast("long")  # seconds, so no time zone is involved
        runs = (stored.where(F.col("run_id").isNotNull()).groupBy("run_id")
                .agg(F.min(times).alias("first"), F.max(times).alias("last")).collect())
        published = []
        for run in runs:
            first, last = (datetime.fromtimestamp(run[name], timezone.utc) for name in ("first", "last"))
            if last != current_block(last) or first > last - BLOCK or (run.run_id, last) in self.done:
                continue
            try:
                message = forecast.forecast_message(
                    self.spark, self.model, self.selection, stored, last, now, run.run_id)
                self.publish(message)
            except Exception:  # the other runs go on; the next check tries this one again
                log.exception("forecast of the run %s failed", run.run_id)
                continue
            self.done.add((run.run_id, last))
            published.append(message)
        return published


def publish_all(blocks, runs, now):
    """Publish what is due. A failure in one part is logged and the other part still runs."""
    published = []
    try:
        message = blocks.publish_due(now)
        if message:
            published.append(message)
    except Exception:
        log.exception("forecast of real data failed")
    try:
        published += runs.publish_due(now)
    except Exception:
        log.exception("forecasts of simulation runs failed")
    return published


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("py4j").setLevel(logging.WARNING)
    model_path = Path(os.environ.get("MODEL_PATH", "models/kp-g1-v4"))
    if not (model_path / "selection.json").is_file():  # check before the slow Spark start
        raise SystemExit(f"No model in {model_path}. Build it with the ML flow, "
                         "see infrastructure/docker/README.md#kp-g1-v4.")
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
    def publish(message):
        publish_forecast(spark, servers, message)

    blocks = BlockForecasts(spark, model, selection, archive_path, publish, datetime.now(timezone.utc))
    runs = RunForecasts(spark, model, selection, archive_path, publish)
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
            # Archiving goes on if forecasting fails; the next check tries again.
            for message in publish_all(blocks, runs, datetime.now(timezone.utc)):
                log.info("published %s: %s, probability %s", message["event_id"],
                         message["status"], message["probability_g1_plus"])
        query.stop()
        log.info("stopped")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
