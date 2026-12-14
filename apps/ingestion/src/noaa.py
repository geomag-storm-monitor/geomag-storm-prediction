"""NOAA SWPC real-time solar wind client: download records and turn them into measurement-v1."""

import gzip
import http.client
import json
import time
import urllib.request
import zlib
from datetime import datetime

from packages.contracts.src import messages

URLS = {
    "mag": "https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json",
    "plasma": "https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json",
}
# Network failures, broken responses, and invalid content.
DOWNLOAD_ERRORS = (OSError, http.client.HTTPException, EOFError, zlib.error, ValueError)

# For each kind of message: contract field -> NOAA field.
NOAA_FIELDS = {
    "mag": {"bz_gsm_nt": "bz_gsm", "by_gsm_nt": "by_gsm"},
    "plasma": {"speed_km_s": "proton_speed", "density_cm3": "proton_density"},
}


def fetch_records(url, timeout=30, attempts=3, retry_delay=5):
    """Download one NOAA JSON list. Raise the last error after the given number of attempts."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    request = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            records = json.loads(body)
            if not isinstance(records, list):
                raise ValueError("NOAA response is not a list")
            return records
        except DOWNLOAD_ERRORS:
            if attempt == attempts:
                raise
            time.sleep(retry_delay)


def to_message(record, kind, received_at_utc):
    """Build one message. Raise KeyError, TypeError, or ValueError for a malformed record."""
    # NOAA time_tag has no time zone marker; the contracts treat it as UTC.
    measured = datetime.strptime(record["time_tag"], "%Y-%m-%dT%H:%M:%S")
    measurement_time = measured.strftime(messages.TIME_FORMAT)
    message = {
        "schema_version": messages.MEASUREMENT_VERSION,
        "event_id": messages.measurement_event_id(record["source"], kind, measurement_time),
        "kind": kind,
        "measurement_time_utc": measurement_time,
        "received_at_utc": received_at_utc,
        "source": record["source"],
        "quality": record["overall_quality"],
        "is_simulated": False,
        "run_id": None,
    }
    for field, noaa_field in NOAA_FIELDS[kind].items():
        if noaa_field in record or field not in messages.OPTIONAL_VALUE_FIELDS:
            message[field] = record[noaa_field]
        else:  # a missing optional NOAA field (By) is null; the other values stay
            message[field] = None
    messages.validate_measurement(message)
    return message


def missing_optional_fields(record, kind):
    """Contract fields of optional values whose NOAA field is absent from the record."""
    return [field for field, noaa_field in NOAA_FIELDS[kind].items()
            if field in messages.OPTIONAL_VALUE_FIELDS and noaa_field not in record]


def normalize(records, kind, received_at_utc):
    """Return the messages of active records, oldest first, the number of malformed records,
    and per optional contract field the number of messages whose NOAA field was absent."""
    result, rejected, missing = [], 0, {}
    for record in records:
        try:
            if record["active"] is True:
                result.append(to_message(record, kind, received_at_utc))
                for field in missing_optional_fields(record, kind):
                    missing[field] = missing.get(field, 0) + 1
        except (KeyError, TypeError, ValueError):
            rejected += 1
    result.sort(key=lambda message: message["measurement_time_utc"])
    return result, rejected, missing
