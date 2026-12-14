"""Read NASA OMNI HRO 1-min files and cache minute values at L1 measurement time.

OMNI records are time-shifted to the Earth's bow shock nose: a record's tag is the expected
arrival time there and word 10 holds the shift in seconds. The live feed and the Kp windows use
the measurement time near L1, so this reader moves values back to it. The per-record shift
follows the phase-front normal and jumps by more than a minute between a third of neighbouring
records (2023), which would pile records onto some minutes and leave others empty. The reader
therefore subtracts a 61-minute running median of the shift. A value lands in the minute that
contains the centre of its 1-min average after that shift; the few records that still land in an
occupied minute are averaged (spacecraft codes keep the smaller code).

Shift methods (--shift-method), compared in #45 after review (docs/data/kp-feature-importance.md):
  trailing  median of the record and the 60 before it; uses no later record (default since
            2026-12-14);
  centered  median of the 30 records before, the record and the 30 after; used by the #45
            analysis, whose scores the trailing median matched;
  record    the record's own shift, unsmoothed; piles records onto some minutes.

The training cache covers 1998-2025. January-October 2026 is the one-time test period of #44: a
cache that includes 2026 is built only with --test-period and into another directory. Records of
the 2026 file that would move back into the last hour of 2025 are then missing from the training
cache; they fall into windows of forecast times from 2026, which training never uses.

The cache holds one compressed NumPy file per UTC year plus a JSON provenance file. Parsing uses
pandas (ml/notebooks/requirements-kp-eda.txt) because plain NumPy text parsing is too slow for
the 150 MB yearly files.

Format: https://omniweb.gsfc.nasa.gov/html/omni_min_data.html (section 4b).
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

# Field name -> (0-based OMNI column, fill value, unit). Bx is the same in GSE and GSM.
FIELDS = {
    "bt_nt": (13, 9999.99, "nT"),
    "bx_gse_nt": (14, 9999.99, "nT"),
    "by_gse_nt": (15, 9999.99, "nT"),
    "bz_gse_nt": (16, 9999.99, "nT"),
    "by_gsm_nt": (17, 9999.99, "nT"),
    "bz_gsm_nt": (18, 9999.99, "nT"),
    "speed_km_s": (21, 99999.9, "km/s"),
    "density_cm3": (25, 999.99, "cm^-3"),
    "temperature_k": (26, 9999999.0, "K"),
    "x_gse_re": (31, 9999.99, "Earth radii"),
    "y_gse_re": (32, 9999.99, "Earth radii"),
    "z_gse_re": (33, 9999.99, "Earth radii"),
}
YEAR, DAY, HOUR, MINUTE = 0, 1, 2, 3
IMF_SPACECRAFT, PLASMA_SPACECRAFT, SPACECRAFT_FILL = 4, 5, 99
TIMESHIFT, TIMESHIFT_FILL = 9, 999999
COLUMNS = sorted({YEAR, DAY, HOUR, MINUTE, IMF_SPACECRAFT, PLASMA_SPACECRAFT, TIMESHIFT,
                  *(column for column, _, _ in FIELDS.values())})
SPACECRAFT = {50: "IMP 8", 51: "Wind", 52: "Wind", 60: "Geotail", 71: "ACE"}
CODE_FIELDS = ("imf_spacecraft", "plasma_spacecraft")
SHIFT_MEDIAN_MINUTES = 61
SHIFT_METHODS = ("centered", "trailing", "record")
TEST_YEAR = 2026
DEFAULT_CACHE = Path("data/processed/omni-1min")
# Last day of definitive Wind/ACE plasma in HRO, from the OMNIWeb page on 2026-12-12. Later
# records are quick-look values and are flagged, not dropped.
DEFINITIVE_END_UTC = datetime(2026, 10, 29, tzinfo=UTC)
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def epoch_minute(when):
    return int((when - EPOCH).total_seconds() // 60)


def year_bounds(year):
    return (epoch_minute(datetime(year, 1, 1, tzinfo=UTC)),
            epoch_minute(datetime(year + 1, 1, 1, tzinfo=UTC)))


def read_table(path):
    """Return the OMNI columns this module uses as a float array (one row per record)."""
    import pandas as pd

    frame = pd.read_csv(path, sep=r"\s+", header=None, usecols=COLUMNS, engine="c")
    table = np.full((len(frame), max(COLUMNS) + 1), np.nan)
    table[:, COLUMNS] = frame[COLUMNS].to_numpy(dtype=float)
    return table


def smoothed_shift(shift, window=SHIFT_MEDIAN_MINUTES, method="trailing"):
    """The shift applied to each record (records in tag order); NaN where none is valid.

    centered and trailing are running medians over window records; record returns the shift
    unchanged.
    """
    import pandas as pd

    if method == "record":
        return np.asarray(shift, dtype=float)
    if method not in SHIFT_METHODS:
        raise ValueError(f"Unknown shift method: {method}")
    return pd.Series(shift).rolling(window, center=method == "centered", min_periods=1).median().to_numpy()


def measured_records(table, method="trailing"):
    """Return the measurement minute (minutes since 1970) and the values of each record.

    Records must be in tag order, one per minute, as in an OMNI yearly file. Records whose
    smoothed shift is undefined get no minute. Fill values become NaN.
    """
    years = table[:, YEAR].astype(int)
    year_start = np.array([epoch_minute(datetime(year, 1, 1, tzinfo=UTC)) for year in np.unique(years)])
    start_of = dict(zip(np.unique(years).tolist(), year_start.tolist()))
    tag = (np.vectorize(start_of.get)(years) + (table[:, DAY] - 1) * 1440
           + table[:, HOUR] * 60 + table[:, MINUTE])
    raw_shift = table[:, TIMESHIFT]
    has_shift = raw_shift != TIMESHIFT_FILL
    shift = smoothed_shift(np.where(has_shift, raw_shift, np.nan), method=method)
    # Centre of the 1-min average (tag + 30 s), moved back by the shift, floored to a minute.
    minute = np.floor((tag * 60 + 30 - shift) / 60)
    values = {name: np.where(np.isclose(table[:, column], fill), np.nan, table[:, column])
              for name, (column, fill, _) in FIELDS.items()}
    imf = table[:, IMF_SPACECRAFT]
    plasma = table[:, PLASMA_SPACECRAFT]
    values["imf_spacecraft"] = np.where(imf == SPACECRAFT_FILL, np.nan, imf)
    values["plasma_spacecraft"] = np.where(plasma == SPACECRAFT_FILL, np.nan, plasma)
    values["timeshift_s"] = np.where(has_shift, raw_shift, np.nan)
    values["applied_shift_s"] = shift
    return minute, values


def grid(minute, values, start, end):
    """Place records on the minute grid [start, end).

    Returns the values and, per field, the number of minutes that received more than one
    valid value (averaged; codes keep the smallest).
    """
    size = end - start
    inside = np.isfinite(minute) & (minute >= start) & (minute < end)
    index = (minute[inside] - start).astype(np.int64)
    result, merged = {}, {}
    for name, series in values.items():
        x = series[inside]
        ok = np.isfinite(x)
        counts = np.bincount(index[ok], minlength=size)
        if name in CODE_FIELDS:
            low = np.full(size, np.inf)
            np.minimum.at(low, index[ok], x[ok])
            column = np.where(counts > 0, low, np.nan)
        else:
            sums = np.bincount(index[ok], weights=x[ok], minlength=size)
            with np.errstate(invalid="ignore", divide="ignore"):
                column = sums / counts
        result[name] = column.astype(np.float32)
        merged[name] = int((counts > 1).sum())
    return result, merged


TIME_BASIS = {
    "centered": f"measurement time near L1: tag + 30 s minus a centred {SHIFT_MEDIAN_MINUTES}-minute running median of the bow-shock shift, floored to the minute",
    "trailing": f"measurement time near L1: tag + 30 s minus a trailing {SHIFT_MEDIAN_MINUTES}-minute running median of the bow-shock shift (the record and the {SHIFT_MEDIAN_MINUTES - 1} before it), floored to the minute",
    "record": "measurement time near L1: tag + 30 s minus the record's own bow-shock shift, floored to the minute",
}


def build_cache(input_dir, output_dir, first_year, last_year, method="trailing", test_period=False):
    """Write one minute file per year and provenance.json; return the provenance record.

    Refuses the 2026 test period unless test_period is set.
    """
    if last_year >= TEST_YEAR and not test_period:
        raise ValueError(f"{TEST_YEAR} is the #44 test period; build it with test_period into another directory")
    output_dir.mkdir(parents=True, exist_ok=True)
    files = {year: input_dir / f"omni_min{year}.asc" for year in range(first_year, last_year + 1)}
    missing = [str(path) for path in files.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing OMNI files: {missing}")
    provenance = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "NASA OMNI HRO 1-min (https://spdf.gsfc.nasa.gov/pub/data/omni/high_res_omni/)",
        "time_basis": TIME_BASIS[method],
        "shift_method": method,
        "includes_test_period": last_year >= TEST_YEAR,
        "merge_rule": "values landing in the same minute are averaged; spacecraft codes keep the smallest code",
        "definitive_end_utc": DEFINITIVE_END_UTC.isoformat(),
        "units": {name: unit for name, (_, _, unit) in FIELDS.items()},
        "spacecraft_codes": SPACECRAFT,
        "files": {},
        "years": {},
    }
    # Records shifted across a year boundary are carried to the neighbouring year.
    carried = {year: [] for year in range(first_year - 1, last_year + 2)}
    for year, path in files.items():
        with path.open("rb") as stream:
            provenance["files"][path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
        minute, values = measured_records(read_table(path), method)
        for target in (year - 1, year, year + 1):
            start, end = year_bounds(target)
            part = np.isfinite(minute) & (minute >= start) & (minute < end)
            carried[target].append((minute[part], {name: series[part] for name, series in values.items()}))
        if year - 1 >= first_year:
            _write_year(output_dir, year - 1, carried.pop(year - 1), provenance)
    _write_year(output_dir, last_year, carried.pop(last_year), provenance)
    (output_dir / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return provenance


def _write_year(output_dir, year, parts, provenance):
    start, end = year_bounds(year)
    minute = np.concatenate([m for m, _ in parts])
    values = {name: np.concatenate([v[name] for _, v in parts]) for name in parts[0][1]}
    gridded, merged = grid(minute, values, start, end)
    np.savez_compressed(output_dir / f"omni_1min_{year}.npz", start_minute=np.int64(start), **gridded)
    provenance["years"][year] = {
        "minutes": end - start,
        "records_placed": int(((minute >= start) & (minute < end)).sum()),
        "merged_minutes": {name: count for name, count in merged.items() if count},
        "coverage_percent": {name: round(100 * float(np.isfinite(gridded[name]).mean()), 1)
                             for name in ("bz_gsm_nt", "by_gsm_nt", "bt_nt", "speed_km_s", "density_cm3")},
    }


def load_minutes(cache_dir, start, end, fields=None):
    """Return {field: float32 array} on the minute grid [start, end) from the cache."""
    begin, finish = epoch_minute(start), epoch_minute(end)
    first = start.year
    last = datetime.fromtimestamp((finish - 1) * 60, UTC).year
    pieces = {}
    for year in range(first, last + 1):
        with np.load(cache_dir / f"omni_1min_{year}.npz") as data:
            year_start = int(data["start_minute"])
            names = fields or [name for name in data.files if name != "start_minute"]
            for name in names:
                pieces.setdefault(name, []).append((year_start, data[name]))
    result = {}
    for name, parts in pieces.items():
        column = np.full(finish - begin, np.nan, dtype=np.float32)
        for year_start, series in parts:
            a, b = max(begin, year_start), min(finish, year_start + len(series))
            if a < b:
                column[a - begin:b - begin] = series[a - year_start:b - year_start]
        result[name] = column
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=Path("data/raw/omni"))
    parser.add_argument("--output", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--first-year", type=int, default=1998)
    parser.add_argument("--last-year", type=int, default=2025)
    parser.add_argument("--shift-method", choices=SHIFT_METHODS, default="trailing")
    parser.add_argument("--test-period", action="store_true",
                        help=f"allow {TEST_YEAR}, the #44 test period; needs an --output other than the training cache")
    args = parser.parse_args()
    if args.test_period and args.output.resolve() == DEFAULT_CACHE.resolve():
        parser.error("a cache with the test period must go to another --output directory")
    try:
        provenance = build_cache(args.input, args.output, args.first_year, args.last_year,
                                 args.shift_method, args.test_period)
    except ValueError as error:
        parser.error(str(error))
    for year, stats in provenance["years"].items():
        print(year, stats["coverage_percent"], "merged minutes (Bz):", stats["merged_minutes"].get("bz_gsm_nt", 0))
    print(f"Cache: {args.output}")


if __name__ == "__main__":
    main()
