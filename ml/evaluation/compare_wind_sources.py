"""Compare DSCOVR solar wind with NASA OMNI and NOAA real-time ACE as hourly means.

The comparison supports the source survey in docs/data/kp-source-survey.md. It reads local
DSCOVR m1m/f1m files with the quality rules of the Kp training table, OMNI HRO 5-min ASCII
files, and optionally NOAA real-time ACE SWEPAM 1-min lists. OMNI time tags are arrival times
at the bow shock nose; the per-record time shift is removed so that all sources are compared
at the measurement time near L1. The script writes a JSON report and prints a summary.
"""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import netCDF4
import numpy as np

from ml.training.kp_sources import QUALITY_EXPECTATIONS

START = datetime(2018, 1, 1, tzinfo=UTC)
END = datetime(2026, 1, 1, tzinfo=UTC)
# Hourly means need at least half of the hour: 30 one-minute or 6 five-minute records.
MIN_DSCOVR_MINUTES = 30
MIN_OMNI_RECORDS = 6
MIN_ACE_MINUTES = 30
# Field name -> (DSCOVR product, DSCOVR variable, expected units, OMNI 0-based column, OMNI fill).
FIELDS = {
    "bt_nt": ("m1m", "bt", "nT", 13, 9999.99),
    "by_gsm_nt": ("m1m", "by_gsm", "nT", 17, 9999.99),
    "bz_gsm_nt": ("m1m", "bz_gsm", "nT", 18, 9999.99),
    "speed_km_s": ("f1m", "proton_speed", "km/s", 21, 99999.9),
    "density_cm3": ("f1m", "proton_density", "cm^-3", 25, 999.99),
    "temperature_k": ("f1m", "proton_temperature", "degrees K", 26, 9999999.0),
}
RATIO_FIELDS = ("bt_nt", "speed_km_s", "density_cm3", "temperature_k")
OMNI_COLUMNS = 46
OMNI_IMF_SPACECRAFT, OMNI_PLASMA_SPACECRAFT = 4, 5
OMNI_TIMESHIFT, OMNI_TIMESHIFT_FILL = 9, 999999
OMNI_SYMH, OMNI_SYMH_FILL = 41, 99999
OMNI_SPACECRAFT = {50: "IMP 8", 51: "Wind", 52: "Wind", 60: "Geotail", 71: "ACE"}
# OMNI uses two codes for Wind (51 and 52); both count as one spacecraft.
WIND_CODES, WIND_CODE = (51, 52), 51
# Disagreement rules for hourly pairs; an episode needs this many bad hours.
SPEED_DIFF_KM_S, SPEED_DIFF_FRACTION = 100.0, 0.15
DENSITY_RATIO = 2.0
EPISODE_MIN_HOURS, EPISODE_MAX_GAP_HOURS = 3, 2
STORM_SYMH_NT = -50.0


def minutes_since(when, start):
    return int((when - start).total_seconds() // 60)


def read_dscovr_minutes(paths, product, start, end):
    """Return minute arrays of accepted DSCOVR values on the grid [start, end)."""
    size = minutes_since(end, start)
    fields = {name: spec for name, spec in FIELDS.items() if spec[0] == product}
    values = {name: np.full(size, np.nan) for name in fields}
    start_ms = start.timestamp() * 1000
    for path in paths:
        with gzip.open(path, "rb") as stream:
            payload = stream.read()
        with netCDF4.Dataset(path.name, memory=payload) as dataset:
            if dataset["time"].units != "milliseconds since 1970-01-01T00:00:00Z":
                raise ValueError(f"Unexpected time units in {path}")
            index = ((np.asarray(dataset["time"][:], dtype=np.int64) - start_ms) // 60_000).astype(np.int64)
            inside = (index >= 0) & (index < size)
            quality = np.ones(len(index), dtype=bool)
            for name, expected in QUALITY_EXPECTATIONS.items():
                quality &= np.ma.filled(dataset[name][:] == expected, False)
            for name, (_, variable, units, _, _) in fields.items():
                if dataset[variable].units != units:
                    raise ValueError(f"Unexpected units for {variable} in {path}")
                # netCDF4 masks product fill, missing, and out-of-range values.
                series = dataset[variable][:]
                accepted = inside & quality & ~np.ma.getmaskarray(series) & np.isfinite(series.data)
                values[name][index[accepted]] = series.data[accepted]
    return values


def parse_omni(rows, start, cadence_minutes=5):
    """Return OMNI values with measurement-time minutes (centre of the average, unshifted).

    HRO 1-min and 5-min files share the first 46 columns; the record centre is half the cadence.
    """
    rows = np.atleast_2d(np.asarray(rows, dtype=float))
    if rows.shape[1] < OMNI_COLUMNS:
        raise ValueError(f"Expected {OMNI_COLUMNS} OMNI columns, got {rows.shape[1]}")
    years = rows[:, 0].astype(int)
    year_start = np.array([minutes_since(datetime(year, 1, 1, tzinfo=UTC), start) for year in years])
    tag = year_start + (rows[:, 1] - 1) * 1440 + rows[:, 2] * 60 + rows[:, 3]
    shift = rows[:, OMNI_TIMESHIFT]
    has_shift = shift != OMNI_TIMESHIFT_FILL
    measured = np.where(has_shift, tag + cadence_minutes / 2 - shift / 60, np.nan)
    values = {}
    for name, (*_, column, fill) in FIELDS.items():
        series = rows[:, column]
        values[name] = np.where(has_shift & ~np.isclose(series, fill), series, np.nan)
    spacecraft = np.where(rows[:, OMNI_IMF_SPACECRAFT] != 99, rows[:, OMNI_IMF_SPACECRAFT],
                          rows[:, OMNI_PLASMA_SPACECRAFT]).astype(int)
    symh = np.where(rows[:, OMNI_SYMH] != OMNI_SYMH_FILL, rows[:, OMNI_SYMH], np.nan)
    return {"tag_minute": tag, "measured_minute": measured, "values": values,
            "spacecraft": spacecraft, "symh_nt": symh}


def hourly_means_from_minutes(minutes, minimum):
    hours = len(minutes) // 60
    grid = minutes[:hours * 60].reshape(hours, 60)
    counts = np.isfinite(grid).sum(axis=1)
    sums = np.nansum(grid, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        means = sums / counts
    means[counts < minimum] = np.nan
    return means


def hourly_means_from_samples(minute, values, hours, minimum):
    """Average irregular samples into hours; samples outside the grid are ignored."""
    ok = np.isfinite(minute) & np.isfinite(values)
    hour = np.floor(minute[ok] / 60).astype(np.int64)
    inside = (hour >= 0) & (hour < hours)
    sums = np.bincount(hour[inside], weights=values[ok][inside], minlength=hours)
    counts = np.bincount(hour[inside], minlength=hours)
    with np.errstate(invalid="ignore", divide="ignore"):
        means = sums / counts
    means[counts < minimum] = np.nan
    return means


def hourly_mode(minute, codes, hours):
    """Most frequent spacecraft code per hour, 0 where the hour has no record."""
    ok = np.isfinite(minute) & (codes != 99)
    hour = np.floor(minute[ok] / 60).astype(np.int64)
    inside = (hour >= 0) & (hour < hours)
    result = np.zeros(hours, dtype=int)
    best = np.zeros(hours, dtype=int)
    for code in sorted(set(codes[ok][inside].tolist())):
        counts = np.bincount(hour[inside][codes[ok][inside] == code], minlength=hours)
        better = counts > best
        result[better], best[better] = code, counts[better]
    return result


def merge_wind_codes(codes):
    """Map both OMNI Wind codes to one, so hourly modes and counts treat Wind as one spacecraft."""
    codes = np.asarray(codes)
    return np.where(np.isin(codes, WIND_CODES), WIND_CODE, codes)


def spacecraft_hours(codes):
    """Hours per spacecraft name; codes that share a name are added, not overwritten."""
    hours = Counter()
    for code, count in Counter(np.asarray(codes).tolist()).items():
        hours[OMNI_SPACECRAFT.get(code, "none" if code == 0 else str(code))] += count
    return dict(sorted(hours.items()))


def hourly_minimum(minute, values, hours):
    ok = np.isfinite(minute) & np.isfinite(values)
    hour = np.floor(minute[ok] / 60).astype(np.int64)
    inside = (hour >= 0) & (hour < hours)
    result = np.full(hours, np.inf)
    np.minimum.at(result, hour[inside], values[ok][inside])
    result[np.isinf(result)] = np.nan
    return result


def pair_statistics(reference, other, ratio):
    paired = np.isfinite(reference) & np.isfinite(other)
    count = int(paired.sum())
    if count < 3:
        return {"hours": count}
    difference = other[paired] - reference[paired]
    stats = {
        "hours": count,
        "correlation": float(np.corrcoef(reference[paired], other[paired])[0, 1]),
        "median_difference": float(np.median(difference)),
        "median_absolute_deviation": float(np.median(np.abs(difference - np.median(difference)))),
    }
    if ratio:
        with np.errstate(invalid="ignore", divide="ignore"):
            stats["median_ratio"] = float(np.nanmedian(other[paired] / reference[paired]))
    return stats


def speed_disagrees(reference, other):
    with np.errstate(invalid="ignore", divide="ignore"):
        difference = np.abs(other - reference)
        return (difference > SPEED_DIFF_KM_S) & (difference / np.maximum(reference, other) > SPEED_DIFF_FRACTION)


def density_disagrees(reference, other):
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.abs(np.log(other / reference)) > np.log(DENSITY_RATIO)


def bad_percent(bad_hours, paired_hours):
    """Share of disagreeing hours; None when there is no paired hour to judge."""
    return round(100 * bad_hours / paired_hours, 1) if paired_hours else None


def episodes(bad, max_gap=EPISODE_MAX_GAP_HOURS, min_hours=EPISODE_MIN_HOURS):
    """Group bad hours separated by at most max_gap hours; keep groups with min_hours bad hours."""
    found = []
    indices = np.flatnonzero(bad)
    if not len(indices):
        return found
    first = previous = int(indices[0])
    for index in indices[1:]:
        if index - previous > max_gap + 1:
            found.append((first, previous))
            first = int(index)
        previous = int(index)
    found.append((first, previous))
    return [(a, b) for a, b in found if bad[a:b + 1].sum() >= min_hours]


def read_ace_hourly(paths, start, hours):
    """Hourly speed and density from NOAA real-time ACE SWEPAM lists (status 0 only)."""
    minute_speed = {}
    minute_density = {}
    for path in paths:
        for line in Path(path).read_text(encoding="ascii").splitlines():
            if not line.strip() or line[0] in ":#":
                continue
            parts = line.split()
            if int(parts[6]) != 0:
                continue
            when = datetime(int(parts[0]), int(parts[1]), int(parts[2]),
                            int(parts[3][:2]), int(parts[3][2:]), tzinfo=UTC)
            minute = minutes_since(when, start)
            density, speed = float(parts[7]), float(parts[8])
            if speed > -9999:
                minute_speed[minute] = speed
            if density > -9999:
                minute_density[minute] = density
    result = {}
    for name, series in (("speed_km_s", minute_speed), ("density_cm3", minute_density)):
        minutes = np.array(list(series), dtype=float)
        values = np.array(list(series.values()), dtype=float)
        result[name] = hourly_means_from_samples(minutes, values, hours, MIN_ACE_MINUTES)
    return result


def ace_periods(paths):
    """Group ACE daily files into runs of consecutive dates."""
    days = sorted(datetime.strptime(Path(path).name[:8], "%Y%m%d").replace(tzinfo=UTC) for path in paths)
    runs = []
    for day in days:
        if runs and (day - runs[-1][-1]).days == 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    return runs


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_safe(value):
    """Replace NaN and infinity, which JSON cannot represent, with null, recursively."""
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def write_report(path, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_safe(report), indent=2, allow_nan=False), encoding="utf-8")


def hour_label(start, hour):
    return datetime.fromtimestamp(start.timestamp() + hour * 3600, UTC).strftime("%Y-%m-%dT%H:%MZ")


def compare(dscovr_dir, omni_dir, ace_dir, start, end):
    hours = minutes_since(end, start) // 60
    dscovr_files = {product: sorted(Path(dscovr_dir).glob(f"oe_{product}_dscovr_s*_pub.nc.gz"))
                    for product in ("m1m", "f1m")}
    minutes = {}
    for product, paths in dscovr_files.items():
        minutes.update(read_dscovr_minutes(paths, product, start, end))
    omni_files = sorted(Path(omni_dir).glob("omni_5min*.asc"))
    if not omni_files:
        raise FileNotFoundError(f"No omni_5min*.asc files in {omni_dir}")
    omni = parse_omni(np.concatenate([np.loadtxt(path, usecols=range(OMNI_COLUMNS), ndmin=2)
                                      for path in omni_files]), start)

    dscovr = {name: hourly_means_from_minutes(series, MIN_DSCOVR_MINUTES) for name, series in minutes.items()}
    measured = omni["measured_minute"]
    omni_hourly = {name: hourly_means_from_samples(measured, omni["values"][name], hours, MIN_OMNI_RECORDS)
                   for name in FIELDS}
    spacecraft = hourly_mode(measured, merge_wind_codes(omni["spacecraft"]), hours)
    symh = hourly_minimum(omni["tag_minute"], omni["symh_nt"], hours)
    minute_year = np.array([datetime.fromtimestamp(start.timestamp() + 60 * m, UTC).year
                            for m in range(0, minutes_since(end, start), 1440)]).repeat(1440)
    hour_year = minute_year[::60][:hours]
    years = sorted(set(hour_year.tolist()))

    report = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "range_utc": [start.isoformat(), end.isoformat()],
        "inputs": {
            "dscovr_files": {product: len(paths) for product, paths in dscovr_files.items()},
            "dscovr_quality_rules": QUALITY_EXPECTATIONS,
            "omni_files": {path.name: sha256(path) for path in omni_files},
        },
        "parameters": {
            "min_dscovr_minutes_per_hour": MIN_DSCOVR_MINUTES,
            "min_omni_records_per_hour": MIN_OMNI_RECORDS,
            "speed_rule": f"|diff| > {SPEED_DIFF_KM_S} km/s and > {SPEED_DIFF_FRACTION:.0%} of the larger value",
            "density_rule": f"ratio outside 1/{DENSITY_RATIO}-{DENSITY_RATIO}",
            "episode": f">= {EPISODE_MIN_HOURS} bad hours, gaps <= {EPISODE_MAX_GAP_HOURS} h merged",
            "storm_proxy": f"OMNI SYM/H minimum <= {STORM_SYMH_NT} nT (not a label)",
        },
        "dscovr_coverage_percent": {},
        "omni_spacecraft_hours": {},
        "comparison": {name: {} for name in FIELDS},
        "disagreement": {},
        "ace_checks": [],
    }
    for year in years:
        in_year = minute_year[:len(minutes["bt_nt"])] == year
        report["dscovr_coverage_percent"][year] = {
            name: round(100 * float(np.isfinite(series[in_year]).mean()), 1) for name, series in minutes.items()}
        report["omni_spacecraft_hours"][year] = spacecraft_hours(spacecraft[hour_year == year])
        for name in FIELDS:
            mask = hour_year == year
            report["comparison"][name][year] = pair_statistics(
                np.where(mask, dscovr[name], np.nan), np.where(mask, omni_hourly[name], np.nan),
                name in RATIO_FIELDS)
    for name in FIELDS:
        report["comparison"][name]["all"] = pair_statistics(dscovr[name], omni_hourly[name], name in RATIO_FIELDS)

    for name, rule in (("speed_km_s", speed_disagrees), ("density_cm3", density_disagrees)):
        paired = np.isfinite(dscovr[name]) & np.isfinite(omni_hourly[name])
        bad = paired & rule(dscovr[name], omni_hourly[name])
        found = episodes(bad)
        per_year = {}
        for year in years:
            in_year = hour_year == year
            year_episodes = [(a, b) for a, b in found if hour_year[a] == year]
            paired_hours, bad_hours = int((paired & in_year).sum()), int((bad & in_year).sum())
            per_year[year] = {
                "paired_hours": paired_hours,
                "bad_hours": bad_hours,
                "bad_percent": bad_percent(bad_hours, paired_hours),
                "episodes": len(year_episodes),
                "storm_episodes": sum(1 for a, b in year_episodes if np.nanmin(symh[a:b + 1]) <= STORM_SYMH_NT),
            }
        largest = sorted(found, key=lambda e: -int(bad[e[0]:e[1] + 1].sum()))[:15]
        report["disagreement"][name] = {
            "per_year": per_year,
            "largest_episodes": [{
                "start_utc": hour_label(start, a),
                "end_utc": hour_label(start, b + 1),
                "bad_hours": int(bad[a:b + 1].sum()),
                "dscovr_median": round(float(np.nanmedian(dscovr[name][a:b + 1])), 2),
                "omni_median": round(float(np.nanmedian(omni_hourly[name][a:b + 1])), 2),
                "symh_min_nt": None if np.all(np.isnan(symh[a:b + 1])) else float(np.nanmin(symh[a:b + 1])),
            } for a, b in largest],
        }

    if ace_dir:
        ace_files = sorted(Path(ace_dir).glob("*_ace_swepam_1m.txt"))
        ace = read_ace_hourly(ace_files, start, hours)
        for run in ace_periods(ace_files):
            first = minutes_since(run[0], start) // 60
            last = minutes_since(run[-1], start) // 60 + 24
            window = np.zeros(hours, dtype=bool)
            window[max(0, first):min(hours, last)] = True
            check = {"start_utc": hour_label(start, first), "end_utc": hour_label(start, last),
                     "files": [day.strftime("%Y%m%d") for day in run]}
            for name in ("speed_km_s", "density_cm3"):
                reference = np.where(window, ace[name], np.nan)
                check[name] = {
                    "dscovr_vs_ace": pair_statistics(reference, np.where(window, dscovr[name], np.nan), True),
                    "omni_vs_ace": pair_statistics(reference, np.where(window, omni_hourly[name], np.nan), True),
                }
            report["ace_checks"].append(check)
    return report


def summary(report):
    lines = ["Hourly correlation DSCOVR vs OMNI:"]
    for name, by_year in report["comparison"].items():
        cells = " ".join(f"{year}:{stats.get('correlation', float('nan')):.2f}" for year, stats in by_year.items())
        lines.append(f"  {name:14} {cells}")
    for name, result in report["disagreement"].items():
        lines.append(f"Bad {name} hours per year: " + " ".join(
            f"{year}:" + ("n/a" if stats["bad_percent"] is None else f"{stats['bad_percent']}%")
            for year, stats in result["per_year"].items()))
    for check in report["ace_checks"]:
        for name in ("speed_km_s", "density_cm3"):
            d, o = check[name]["dscovr_vs_ace"], check[name]["omni_vs_ace"]
            lines.append(f"ACE {check['start_utc'][:10]}..{check['end_utc'][:10]} {name}: "
                         f"DSCOVR corr {d.get('correlation', float('nan')):.2f} ratio {d.get('median_ratio', float('nan')):.2f}; "
                         f"OMNI corr {o.get('correlation', float('nan')):.2f} ratio {o.get('median_ratio', float('nan')):.2f}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dscovr-dir", type=Path, default=Path("data/raw/kp-history"))
    parser.add_argument("--omni-dir", type=Path, default=Path("data/raw/omni"))
    parser.add_argument("--ace-dir", type=Path, help="NOAA real-time ACE SWEPAM 1-min lists (optional)")
    parser.add_argument("--start", default=START.date().isoformat(), help="UTC date, inclusive")
    parser.add_argument("--end", default=END.date().isoformat(), help="UTC date, exclusive")
    parser.add_argument("--output", type=Path, default=Path("data/processed/source-comparison/report.json"))
    args = parser.parse_args()
    start = datetime.fromisoformat(args.start).replace(tzinfo=UTC)
    end = datetime.fromisoformat(args.end).replace(tzinfo=UTC)
    report = compare(args.dscovr_dir, args.omni_dir, args.ace_dir, start, end)
    write_report(args.output, report)
    print(summary(report))
    print(f"Report: {args.output}")


if __name__ == "__main__":
    main()
