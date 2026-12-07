"""Verify and decode the pinned NOAA DSCOVR and GFZ source files."""

import gzip
import hashlib
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlparse
from urllib.request import urlopen

import netCDF4
import numpy as np

from packages.contracts.src.kp import BLOCK

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
DSCOVR_FIELDS = {
    "m1m": {"bz_gsm_nt": ("bz_gsm", "nT")},
    "f1m": {
        "speed_km_s": ("proton_speed", "km/s"),
        "density_cm3": ("proton_density", "cm^-3"),
    },
}
QUALITY_EXPECTATIONS = {
    "overall_quality": 0,
    "fill_flag": 0,
    "backfill_flag": 0,
    "future_packet_time_flag": 0,
    "old_packet_time_flag": 0,
}


def source_file(entry, directory):
    """Fetch missing inputs and verify bytes before making them available."""
    path = directory / Path(urlparse(entry["url"]).path).name
    expected = entry["sha256"]
    if path.exists():
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"SHA-256 mismatch: {path}")
        return path
    with urlopen(entry["url"], timeout=45) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {entry['url']}")
    with NamedTemporaryFile(dir=directory, delete=False) as pending:
        pending.write(content)
    temporary = Path(pending.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def read_dscovr(path, product, start, end):
    fields = DSCOVR_FIELDS[product]
    with gzip.open(path, "rb") as stream:
        payload = stream.read()
    with netCDF4.Dataset(path.name, memory=payload) as dataset:
        time_variable = dataset["time"]
        if time_variable.units != "milliseconds since 1970-01-01T00:00:00Z":
            raise ValueError(f"Unexpected time units in {path}")
        times = time_variable[:]
        if np.ma.getmaskarray(times).any() or (times % 60_000 != 0).any():
            raise ValueError(f"Missing or non-minute timestamp in {path}")
        in_window = (times >= start.timestamp() * 1000) & (times < end.timestamp() * 1000)
        times = times[in_window]
        quality = np.ones(len(times), dtype=bool)
        for name, expected in QUALITY_EXPECTATIONS.items():
            quality &= np.ma.filled(dataset[name][:][in_window] == expected, False)
        values = {}
        for field, (variable, units) in fields.items():
            if dataset[variable].units != units:
                raise ValueError(f"Unexpected units for {variable} in {path}")
            # netCDF4 masks product fill, missing, and out-of-range values.
            series = dataset[variable][:][in_window]
            accepted = quality & ~np.ma.getmaskarray(series) & np.isfinite(series.data)
            samples = np.full(len(times), None, dtype=object)
            samples[accepted] = series.data[accepted]
            values[field] = samples.tolist()
        metadata = {
            "product_version": dataset.algorithmVersion,
            "product_id": dataset.id,
            "usage": dataset.license,
            "coverage_start_utc": dataset.time_coverage_start,
            "coverage_end_utc": dataset.time_coverage_end,
            "source_records": len(time_variable),
        }

    records = [
        {
            "measurement_time_utc": (EPOCH + timedelta(milliseconds=int(milliseconds))).isoformat(),
            "received_at_utc": None,
            **{field: series[index] for field, series in values.items()},
        }
        for index, milliseconds in enumerate(times)
    ]
    metadata["in_window_records"] = len(records)
    metadata["invalid_values_in_window"] = {
        field: samples.count(None) for field, samples in values.items()
    }
    return records, metadata


def wdc_kp_thirds(code):
    if code == -1:
        return None
    whole, fraction = divmod(code, 10)
    if not 0 <= code <= 90 or fraction not in (0, 3, 7):
        raise ValueError(f"Invalid WDC Kp code: {code}")
    return whole * 3 + {0: 0, 3: 1, 7: 2}[fraction]


def read_gfz_wdc(path, start, end):
    match = re.fullmatch(r"Kp_def(\d{4})\.wdc", path.name)
    if not match:
        raise ValueError(f"Expected a definitive GFZ WDC file: {path.name}")
    year = int(match[1])
    labels = {}
    source_days = set()
    for line in path.read_text(encoding="ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        if len(line) < 28 or int(line[:2]) != year % 100:
            raise ValueError(f"Invalid WDC date or record in {path}")
        day = datetime(year, int(line[2:4]), int(line[4:6]), tzinfo=UTC)
        if day in source_days:
            raise ValueError(f"Duplicate GFZ date: {day.date()}")
        source_days.add(day)
        for index in range(8):
            when = day + index * BLOCK
            if start <= when < end:
                offset = 12 + 2 * index
                labels[when] = wdc_kp_thirds(int(line[offset:offset + 2]))
    if not source_days:
        raise ValueError(f"No GFZ data records in {path}")
    metadata = {
        "product_version": "1.0; DOI 10.5880/Kp.0001",
        "product_id": path.name,
        "usage": "CC BY 4.0",
        "coverage_start_utc": min(source_days).isoformat(),
        "coverage_end_exclusive_utc": (max(source_days) + timedelta(days=1)).isoformat(),
        "source_records": len(source_days) * 8,
        "in_window_records": len(labels),
    }
    return [
        {"forecast_time_utc": when.isoformat(), "kp_thirds": kp}
        for when, kp in labels.items()
    ], metadata
