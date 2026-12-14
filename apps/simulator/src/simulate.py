"""Publish a synthetic solar wind scenario as simulated measurement-v1 messages.

A run covers the 3 hours before the current 3-hour UTC block and the block's first minute,
all published at once. The times are constructed: each measurement counts as received one
minute after it was taken. The last one shows that the 3 hours before it are complete.
"""

import argparse
import json
import os
import random
from datetime import datetime, timedelta, timezone

from packages.contracts.src import messages

MINUTE = timedelta(minutes=1)
WINDOW = timedelta(hours=3)
# Typical value and random spread: Bz and By in nT, speed in km/s, density in protons per cm3.
QUIET = {"bz_gsm_nt": (1.0, 1.5), "by_gsm_nt": (2.0, 1.5),
         "speed_km_s": (400.0, 8.0), "density_cm3": (5.0, 0.5)}
STORM = {"bz_gsm_nt": (-15.0, 2.0), "by_gsm_nt": (-6.0, 2.0),
         "speed_km_s": (650.0, 15.0), "density_cm3": (15.0, 2.0)}
# Each scenario: its values and how long before the block the measurements stop. The gap
# leaves 50 minutes, fewer than the 60 that kp-g1-v3 needs, and none in the last hour, which
# kp-g1-v1 needs; both models give insufficient_data.
SCENARIOS = {
    "quiet": (QUIET, timedelta(0)),
    "storm": (STORM, timedelta(0)),
    "gap": (QUIET, timedelta(minutes=130)),
}


def current_block(now):
    """Start of the 3-hour UTC block that contains now."""
    return now.replace(hour=now.hour - now.hour % 3, minute=0, second=0, microsecond=0)


def generate(scenario, block, run_id, seed=0):
    """Return the messages of one run in time order. The same arguments give the same result."""
    values, gap = SCENARIOS[scenario]
    noise = random.Random(f"{scenario}:{seed}")
    result = []
    measured = block - WINDOW
    while measured <= block:
        if not block - gap <= measured < block:
            time = measured.strftime(messages.TIME_FORMAT)
            for kind, fields in messages.VALUE_FIELDS.items():  # "mag" and "plasma"
                message = {
                    "schema_version": messages.MEASUREMENT_VERSION,
                    "event_id": messages.measurement_event_id(
                        messages.SIMULATOR_SOURCE, kind, time, run_id),
                    "kind": kind,
                    "measurement_time_utc": time,
                    "received_at_utc": (measured + MINUTE).strftime(messages.TIME_FORMAT),
                    "source": messages.SIMULATOR_SOURCE,
                    "quality": None,
                    "is_simulated": True,
                    "run_id": run_id,
                    **{field: round(noise.gauss(*values[field]), 2) for field in fields},
                }
                messages.validate_measurement(message)
                result.append(message)
        measured += MINUTE
    return result


def publish(batch, producer, timeout=10):
    """Send the messages in order. Raise RuntimeError unless Kafka confirmed all of them."""
    errors = []
    for message in batch:
        producer.produce(
            messages.MEASUREMENT_TOPIC,
            key=message["event_id"],
            value=json.dumps(message),
            on_delivery=lambda error, _: errors.append(error) if error else None,
        )
    unsent = producer.flush(timeout)
    if errors or unsent:
        raise RuntimeError(f"Kafka did not confirm {len(errors) + unsent} messages: "
                           f"{errors[0] if errors else 'no reply'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS)
    parser.add_argument("--seed", type=int, default=0, help="changes the random noise")
    parser.add_argument("--run-id", help="default: the scenario and the current time")
    parser.add_argument("--bootstrap-servers",
                        default=os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"),
                        help="Kafka address, also read from KAFKA_BOOTSTRAP_SERVERS")
    parser.add_argument("--stdout", action="store_true", help="print messages instead of Kafka")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    run_id = args.run_id or f"{args.scenario}-{now:%Y%m%dT%H%M%SZ}"
    block = current_block(now)
    try:
        batch = generate(args.scenario, block, run_id, args.seed)
    except ValueError as error:
        parser.error(f"unusable run id: {error}")
    if args.stdout:
        for message in batch:
            print(json.dumps(message))
        return
    # Imported here so that printing and the tests work without the library.
    from confluent_kafka import Producer

    publish(batch, Producer({
        "bootstrap.servers": args.bootstrap_servers,
        "enable.idempotence": True,  # retries must not change the order
        "message.timeout.ms": 10000,
    }))
    print(f"published {len(batch)} simulated measurements")
    print(f"run_id: {run_id}")
    print(f"forecast block: {block.strftime(messages.TIME_FORMAT)}")


if __name__ == "__main__":
    main()
