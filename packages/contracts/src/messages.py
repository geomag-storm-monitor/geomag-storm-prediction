"""Kafka topics and versioned JSON messages of the live flow.

Only the standard library is used, so producers and consumers do not need Spark.
"""

import math
from datetime import datetime, timedelta

MEASUREMENT_TOPIC = "solarwind.measurements.v1"
FORECAST_TOPIC = "solarwind.forecasts.v1"
MEASUREMENT_VERSION = "measurement-v1"
FORECAST_VERSION = "forecast-v1"
SIMULATOR_SOURCE = "simulator"
BLOCK = timedelta(hours=3)
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Measured values carried by each kind of measurement message.
VALUE_FIELDS = {"mag": ("bz_gsm_nt", "by_gsm_nt"), "plasma": ("speed_km_s", "density_cm3")}
# Value fields added to measurement-v1 later. Producers always send them; a message written
# before the addition may omit them, and readers treat a missing field as null.
OPTIONAL_VALUE_FIELDS = frozenset({"by_gsm_nt"})
MEASUREMENT_FIELDS = (
    "schema_version", "event_id", "kind", "measurement_time_utc", "received_at_utc",
    "source", "quality", "is_simulated", "run_id",
)

# Model features of a forecast, per feature_version. Counts are whole minutes with the given
# upper limit; other values may be null. kp-features-v2 belonged to kp-g1-v1 (removed in #50);
# stored messages with it stay valid, and its names stay FEATURE_COUNTS and FEATURE_VALUES. kp-features-v3 belongs to kp-g1-v3 (#44): the 8 model
# features and the minute counts behind its coverage rule (packages/contracts/src/kp.py).
# kp-features-v4 belongs to kp-g1-v4 (#48): v3 with the 0.95 percentile instead of the maxima.
FEATURE_COUNTS = {
    "bz_minutes": 180, "speed_minutes": 180, "density_minutes": 180,
    "bz_negative_minutes": 180, "bz_recent_60_minutes": 60,
}
FEATURE_VALUES = (
    "bz_gsm_mean_nt", "speed_mean_km_s", "density_mean_cm3", "bz_min_nt", "bz_recent_60_mean_nt",
)
FEATURE_COUNTS_V3 = {"bz_minutes": 180, "plasma_minutes": 180, "newell_minutes": 180, "pressure_minutes": 180}
FEATURE_VALUES_V3 = (
    "newell_mean", "newell_last60_mean", "pressure_max_npa", "doy_cos",
    "speed_max_km_s", "ey_max_mv_m", "ut_cos", "ey_mean_mv_m",
)
FEATURE_VALUES_V4 = (
    "newell_mean", "newell_last60_mean", "pressure_p95_npa", "doy_cos",
    "speed_p95_km_s", "ey_p95_mv_m", "ut_cos", "ey_mean_mv_m",
)
FORECAST_FEATURES = {
    "kp-features-v2": (FEATURE_COUNTS, FEATURE_VALUES),
    "kp-features-v3": (FEATURE_COUNTS_V3, FEATURE_VALUES_V3),
    "kp-features-v4": (FEATURE_COUNTS_V3, FEATURE_VALUES_V4),
}
FORECAST_FIELDS = (
    "schema_version", "event_id", "forecast_time_utc", "target_end_utc", "issued_at_utc",
    "status", "probability_g1_plus", "threshold", "above_threshold", "model_version",
    "feature_version", "features", "sources", "is_simulated", "run_id",
)


def measurement_event_id(source, kind, measurement_time_utc, run_id=None):
    return f"{source}:{kind}:{measurement_time_utc}:{run_id or 'live'}"


def forecast_event_id(model_version, forecast_time_utc, run_id=None):
    return f"{model_version}:{forecast_time_utc}:{run_id or 'live'}"


def _require(condition, problem):
    if not condition:
        raise ValueError(problem)


def _time(message, field):
    text = message[field]
    try:
        value = datetime.strptime(text, TIME_FORMAT)
    except (TypeError, ValueError):
        value = None
    _require(value is not None and value.strftime(TIME_FORMAT) == text,
             f"{field} must be a UTC time like 2026-01-01T00:00:00Z")
    return value


def _is_number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:  # a whole number too large for a float
        return False


def _text(value):
    return isinstance(value, str) and bool(value)


def _check_mode(message):
    _require(type(message["is_simulated"]) is bool, "is_simulated must be true or false")
    run_id = message["run_id"]
    if message["is_simulated"]:
        _require(_text(run_id) and run_id != "live" and ":" not in run_id,
                 "simulated messages need a run_id without ':' and other than 'live'")
    else:
        _require(run_id is None, "real data must have run_id null")


def validate_measurement(message):
    """Raise ValueError unless the message follows measurement-v1."""
    _require(isinstance(message, dict), "message must be a JSON object")
    kind = message.get("kind")
    _require(isinstance(kind, str) and kind in VALUE_FIELDS, "kind must be 'mag' or 'plasma'")
    allowed = {*MEASUREMENT_FIELDS, *VALUE_FIELDS[kind]}
    required = allowed - OPTIONAL_VALUE_FIELDS
    _require(required <= set(message) <= allowed,
             f"fields must be {sorted(required)}, optionally with {sorted(allowed - required)}")
    _require(message["schema_version"] == MEASUREMENT_VERSION, "unknown schema_version")
    _time(message, "measurement_time_utc")
    _time(message, "received_at_utc")
    _check_mode(message)
    _require(_text(message["source"]), "source must be a non-empty string")
    _require((message["source"] == SIMULATOR_SOURCE) == message["is_simulated"],
             "the 'simulator' source and is_simulated must agree")
    _require(message["quality"] is None or type(message["quality"]) is int,
             "quality must be a whole number or null")
    for field in VALUE_FIELDS[kind]:
        value = message.get(field)
        _require(value is None or _is_number(value), f"{field} must be a number or null")
    _require(message["event_id"] == measurement_event_id(
        message["source"], kind, message["measurement_time_utc"], message["run_id"]
    ), "event_id does not match the message")


def validate_forecast(message):
    """Raise ValueError unless the message follows forecast-v1."""
    _require(isinstance(message, dict), "message must be a JSON object")
    _require(set(message) == set(FORECAST_FIELDS), f"fields must be exactly {sorted(FORECAST_FIELDS)}")
    _require(message["schema_version"] == FORECAST_VERSION, "unknown schema_version")
    start = _time(message, "forecast_time_utc")
    _require(start.hour % 3 == 0 and start.minute == 0 and start.second == 0,
             "forecast_time_utc must start a 3-hour UTC block")
    _require(_time(message, "target_end_utc") - start == BLOCK, "target_end_utc must be 3 hours later")
    _time(message, "issued_at_utc")
    _check_mode(message)
    _require(_text(message["model_version"]) and _text(message["feature_version"]),
             "model_version and feature_version are required")

    threshold, probability = message["threshold"], message["probability_g1_plus"]
    _require(_is_number(threshold) and 0 <= threshold <= 1, "threshold must be between 0 and 1")
    status = message["status"]
    _require(status in ("forecast", "insufficient_data"), "unknown status")
    if status == "forecast":
        _require(_is_number(probability) and 0 <= probability <= 1, "probability must be between 0 and 1")
        _require(message["above_threshold"] is (probability >= threshold),
                 "above_threshold does not match the probability")
    else:
        _require(probability is None and message["above_threshold"] is None,
                 "without a forecast, probability and above_threshold must be null")

    _require(message["feature_version"] in FORECAST_FEATURES,
             f"feature_version must be one of {sorted(FORECAST_FEATURES)}")
    counts, values = FORECAST_FEATURES[message["feature_version"]]
    features = message["features"]
    _require(isinstance(features, dict) and set(features) == {*counts, *values},
             f"features must hold exactly the fields of {message['feature_version']}")
    for field, limit in counts.items():
        _require(type(features[field]) is int and 0 <= features[field] <= limit,
                 f"{field} must be a whole number from 0 to {limit}")
    for field in values:
        _require(features[field] is None or _is_number(features[field]), f"{field} must be a number or null")

    sources = message["sources"]
    _require(isinstance(sources, list) and all(map(_text, sources)) and len(sources) == len(set(sources)),
             "sources must be a list of different source names")
    if message["is_simulated"]:
        _require(sources == [SIMULATOR_SOURCE], "a simulated forecast has only the 'simulator' source")
    else:
        _require(SIMULATOR_SOURCE not in sources, "a real forecast cannot use simulated data")
        _require(bool(sources) or status == "insufficient_data", "a forecast needs at least one source")
    _require(message["event_id"] == forecast_event_id(
        message["model_version"], message["forecast_time_utc"], message["run_id"]
    ), "event_id does not match the message")
