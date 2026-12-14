"""Poll NOAA and publish every measurement once.

Messages go to Kafka. With --stdout they are printed instead, one JSON object per line.
"""

import argparse
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from apps.ingestion.src import noaa
from apps.ingestion.src.kafka_publisher import KafkaPublisher
from packages.contracts.src import messages

# Identifiers are kept while their record is in the file, and at least this long after measurement.
REMEMBER = timedelta(hours=48)
log = logging.getLogger("ingestion")


def utc_now():
    return datetime.now(timezone.utc)


def print_message(message):
    print(json.dumps(message), flush=True)


class Collector:
    def __init__(self, publish, fetch=noaa.fetch_records, urls=noaa.URLS, now=utc_now,
                 stale_after=timedelta(minutes=10)):
        self.publish, self.fetch, self.urls, self.now = publish, fetch, urls, now
        self.stale_after = stale_after
        self.published = {kind: {} for kind in urls}  # event_id -> measurement_time_utc

    def poll(self):
        """Process both files once. Return the number of new messages per kind, None on failure."""
        return {kind: self._poll_one(kind, url) for kind, url in self.urls.items()}

    def _poll_one(self, kind, url):
        try:
            records = self.fetch(url)
        except noaa.DOWNLOAD_ERRORS as error:  # one failing file must not stop the other
            log.error("%s: download failed: %s", kind, error)
            return None
        received = self.now()
        batch, rejected, missing = noaa.normalize(records, kind, received.strftime(messages.TIME_FORMAT))
        new, published = 0, self.published[kind]
        for message in batch:
            if message["event_id"] in published:
                continue
            try:
                self.publish(message)
            except Exception as error:  # the next poll retries this and the later messages
                log.error("%s: publishing failed after %d messages: %s", kind, new, error)
                return None
            published[message["event_id"]] = message["measurement_time_utc"]
            new += 1
        log.info("%s: %d new of %d active records, %d rejected", kind, new, len(batch), rejected)
        for field, count in sorted(missing.items()):
            log.warning("%s: %d records without the NOAA field of %s, sent as null", kind, count, field)
        self._check_freshness(kind, batch, received)
        self._forget_old(kind, batch, received)
        return new

    def _forget_old(self, kind, batch, received):
        # A record that is still in the file would be published again if it were forgotten.
        present = {message["event_id"] for message in batch}
        oldest = (received - REMEMBER).strftime(messages.TIME_FORMAT)
        self.published[kind] = {key: value for key, value in self.published[kind].items()
                                if key in present or value >= oldest}

    def _check_freshness(self, kind, batch, received):
        if not batch:
            log.warning("%s: no active records", kind)
            return
        newest = batch[-1]["measurement_time_utc"]
        measured = datetime.strptime(newest, messages.TIME_FORMAT).replace(tzinfo=timezone.utc)
        if received - measured > self.stale_after:
            log.warning("%s: stale data, newest measurement is %s", kind, newest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mag-url", default=noaa.URLS["mag"])
    parser.add_argument("--plasma-url", default=noaa.URLS["plasma"])
    parser.add_argument("--interval", type=float, default=60, help="seconds between polls")
    parser.add_argument("--timeout", type=float, default=30, help="seconds per request")
    parser.add_argument("--attempts", type=int, default=3, help="requests per file and poll")
    parser.add_argument("--retry-delay", type=float, default=5, help="seconds between requests")
    parser.add_argument("--stale-after", type=float, default=10, help="minutes before a warning")
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument("--bootstrap-servers",
                        default=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
                        help="Kafka address, also read from KAFKA_BOOTSTRAP_SERVERS")
    parser.add_argument("--delivery-timeout", type=float, default=10,
                        help="seconds to wait for Kafka to confirm a message")
    parser.add_argument("--stdout", action="store_true", help="print messages instead of Kafka")
    args = parser.parse_args()
    if args.attempts < 1 or args.interval <= 0:
        parser.error("--attempts must be at least 1 and --interval above 0")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    collector = Collector(
        publish=(print_message if args.stdout
                 else KafkaPublisher(args.bootstrap_servers, args.delivery_timeout).send),
        fetch=lambda url: noaa.fetch_records(url, args.timeout, args.attempts, args.retry_delay),
        urls={"mag": args.mag_url, "plasma": args.plasma_url},
        stale_after=timedelta(minutes=args.stale_after),
    )
    try:
        while True:
            result = collector.poll()
            if args.once:
                raise SystemExit(1 if None in result.values() else 0)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log.info("stopped")


if __name__ == "__main__":
    main()
