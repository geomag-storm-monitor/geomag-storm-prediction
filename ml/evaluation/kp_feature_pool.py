"""Build the 3-hour block table with the full candidate feature pool for the Kp analysis (#45).

One row per forecast time t on the 3-hour UTC grid. Inputs come only from before t:

- solar wind and IMF from the OMNI 1-min cache (ml/training/omni_sources.py, L1 measurement
  time), window [t - 3 h, t), its last 15/30/60 minutes, and the previous window [t - 6 h, t - 3 h);
- GFZ definitive Kp of the blocks ending at or before t, standing in for the NOAA estimate that
  is available live at t (its importance may be overstated);
- OMNI2 hourly Dst for hours that ended at least one hour before t (Kyoto real-time delay);
- OMNI2 F10.7 of the previous UTC day.

The label is GFZ definitive Kp of [t, t + 3 h): G1+ when Kp >= 5- (14 thirds). Counts of
minutes are stored as fractions of the window because the OMNI shift leaves about 6 % of
minutes empty (see omni_sources.py). Forecast times whose label block starts in 2026 are
refused: January-October 2026 is the untouched test period of #44.

Coupling functions use minutes where both IMF and plasma exist:
  Ey = v * Bs * 1e-3 [mV/m], Bs = max(0, -Bz);
  Newell = v^(4/3) * BT^(2/3) * sin^(8/3)(theta / 2) [raw units], BT = sqrt(By^2 + Bz^2);
  epsilon = 0.01989 * v * B^2 * sin^4(theta / 2) [GW] (Akasofu, l0 = 7 Earth radii);
  Boyle = 1e-4 * v^2 + 11.7 * B * sin^3(theta / 2) [kV];
with theta = atan2(By_GSM, Bz_GSM), v in km/s and B in nT. Pressure = 1.6726e-6 * n * v^2 [nPa].
"""

import argparse
import hashlib
import json
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from ml.training.kp_sources import read_gfz_wdc
from ml.training.omni_sources import epoch_minute, load_minutes

BLOCK_MINUTES = 180
G1_KP_THIRDS = 14
TEST_START = datetime(2026, 1, 1, tzinfo=UTC)
EARTH_RADIUS_KM = 6371.0
OMNI2_DST, OMNI2_DST_FILL = 40, 99999
OMNI2_F107, OMNI2_F107_FILL = 50, 999.9
MINUTE_FIELDS = ("bz_gsm_nt", "by_gsm_nt", "bx_gse_nt", "bt_nt", "speed_km_s", "density_cm3",
                 "temperature_k", "x_gse_re", "y_gse_re", "z_gse_re", "imf_spacecraft",
                 "plasma_spacecraft")
WIND_CODES, ACE_CODES = (51, 52), (71,)


def nanmean(x, axis=1):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(x, axis=axis)


def nanreduce(function, x, axis=1):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return function(x, axis=axis)


def fraction(mask, valid):
    """Share of valid minutes where mask holds; NaN without valid minutes."""
    count = valid.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(count > 0, (mask & valid).sum(axis=1) / count, np.nan)


def longest_run(mask):
    """Longest run of consecutive True minutes per row, as a fraction of the window."""
    run = np.zeros(mask.shape[0])
    best = np.zeros(mask.shape[0])
    for column in range(mask.shape[1]):
        run = (run + 1) * mask[:, column]
        best = np.maximum(best, run)
    return best / mask.shape[1]


def trend(x, minutes=60):
    """Mean of the last minutes minus mean of the first minutes of the window."""
    return nanmean(x[:, -minutes:]) - nanmean(x[:, :minutes])


def largest_step(x, minutes=10):
    """Largest rise between consecutive 10-minute means in the window."""
    means = nanmean(x.reshape(x.shape[0], -1, minutes), axis=2)
    return nanreduce(np.nanmax, np.diff(means, axis=1))


def coupling(m):
    """Minute-level coupling functions from a dict of (blocks, 180) arrays."""
    bz, by, bt, v = m["bz_gsm_nt"], m["by_gsm_nt"], m["bt_nt"], m["speed_km_s"]
    theta = np.arctan2(by, bz)
    half = np.abs(np.sin(theta / 2))
    transverse = np.hypot(by, bz)
    return {
        "ey": v * np.maximum(0.0, -bz) * 1e-3,
        "newell": v ** (4 / 3) * transverse ** (2 / 3) * half ** (8 / 3),
        "epsilon": 0.01989 * v * bt ** 2 * half ** 4,
        "boyle": 1e-4 * v ** 2 + 11.7 * bt * half ** 3,
        "sin2_half": half ** 2,
        "pressure": 1.6726e-6 * m["density_cm3"] * v ** 2,
    }


def dominant(codes, wanted):
    """Share of minutes of a window from the given spacecraft codes."""
    valid = np.isfinite(codes)
    return fraction(np.isin(codes, wanted), valid)


def window_features(current, previous):
    """Features of the window [t - 3 h, t) and the previous window; arrays are (blocks, 180)."""
    c, p = current, previous
    cc, pc = coupling(c), coupling(p)
    bz, by, bt, v, n = c["bz_gsm_nt"], c["by_gsm_nt"], c["bt_nt"], c["speed_km_s"], c["density_cm3"]
    bz_ok, v_ok = np.isfinite(bz), np.isfinite(v)
    south = bz < 0
    features = {
        "bz_fraction": bz_ok.mean(axis=1),
        "plasma_fraction": v_ok.mean(axis=1),
        "imf_wind_share": dominant(c["imf_spacecraft"], WIND_CODES),
        "imf_ace_share": dominant(c["imf_spacecraft"], ACE_CODES),
        # IMF
        "bz_mean_nt": nanmean(bz),
        "bz_min_nt": nanreduce(np.nanmin, bz),
        "bz_max_nt": nanreduce(np.nanmax, bz),
        "bz_std_nt": nanreduce(np.nanstd, bz),
        "bz_last60_mean_nt": nanmean(bz[:, -60:]),
        "bz_last30_mean_nt": nanmean(bz[:, -30:]),
        "bz_last15_mean_nt": nanmean(bz[:, -15:]),
        "bz_trend_nt": trend(bz),
        "bz_south_fraction": fraction(south, bz_ok),
        "bz_south_longest_run": longest_run(south & bz_ok),
        "bs_mean_nt": nanmean(np.maximum(0.0, -bz)),
        "by_mean_nt": nanmean(by),
        "by_abs_mean_nt": nanmean(np.abs(by)),
        "bt_mean_nt": nanmean(bt),
        "bt_max_nt": nanreduce(np.nanmax, bt),
        "b_vector_std_nt": np.sqrt(nanreduce(np.nanvar, c["bx_gse_nt"]) + nanreduce(np.nanvar, by)
                                   + nanreduce(np.nanvar, bz)),
        "clock_sin2_half_mean": nanmean(cc["sin2_half"]),
        # plasma
        "speed_mean_km_s": nanmean(v),
        "speed_max_km_s": nanreduce(np.nanmax, v),
        "speed_std_km_s": nanreduce(np.nanstd, v),
        "speed_last60_mean_km_s": nanmean(v[:, -60:]),
        "speed_trend_km_s": trend(v),
        "speed_step_km_s": largest_step(v),
        "density_mean_cm3": nanmean(n),
        "density_max_cm3": nanreduce(np.nanmax, n),
        "density_last60_mean_cm3": nanmean(n[:, -60:]),
        "density_step_cm3": largest_step(n),
        "pressure_mean_npa": nanmean(cc["pressure"]),
        "pressure_max_npa": nanreduce(np.nanmax, cc["pressure"]),
        "log10_temperature_mean_k": nanmean(np.log10(c["temperature_k"])),
        # coupling
        "ey_mean_mv_m": nanmean(cc["ey"]),
        "ey_max_mv_m": nanreduce(np.nanmax, cc["ey"]),
        "ey_last60_mean_mv_m": nanmean(cc["ey"][:, -60:]),
        "newell_mean": nanmean(cc["newell"]),
        "newell_last60_mean": nanmean(cc["newell"][:, -60:]),
        "epsilon_mean_gw": nanmean(cc["epsilon"]),
        "epsilon_last60_mean_gw": nanmean(cc["epsilon"][:, -60:]),
        "boyle_mean_kv": nanmean(cc["boyle"]),
        # previous window [t - 6 h, t - 3 h)
        "prev_bz_mean_nt": nanmean(p["bz_gsm_nt"]),
        "prev_bz_south_fraction": fraction(p["bz_gsm_nt"] < 0, np.isfinite(p["bz_gsm_nt"])),
        "prev_speed_mean_km_s": nanmean(p["speed_km_s"]),
        "prev_ey_mean_mv_m": nanmean(pc["ey"]),
        "prev_newell_mean": nanmean(pc["newell"]),
        "prev_pressure_mean_npa": nanmean(pc["pressure"]),
        # propagation from L1
        "l1_delay_min": nanmean(c["x_gse_re"] * EARTH_RADIUS_KM / v) / 60,
        "l1_offset_re": nanmean(np.hypot(c["y_gse_re"], c["z_gse_re"])),
    }
    return features


def read_gfz_kp(directory, first_year, last_year):
    """Return {block start (UTC) -> Kp thirds or None} and the file checksums."""
    kp, files = {}, {}
    for year in range(first_year, last_year + 1):
        path = directory / f"Kp_def{year}.wdc"
        records, _ = read_gfz_wdc(path, datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC))
        kp.update({datetime.fromisoformat(r["forecast_time_utc"]): r["kp_thirds"] for r in records})
        files[path.name] = sha256(path)
    return kp, files


def read_omni2(directory, first_year, last_year):
    """Return Dst [nT] and F10.7 [sfu] indexed by hours since 1970, plus file checksums."""
    import pandas as pd

    first_hour = epoch_minute(datetime(first_year, 1, 1, tzinfo=UTC)) // 60
    last_hour = epoch_minute(datetime(last_year + 1, 1, 1, tzinfo=UTC)) // 60
    dst = np.full(last_hour - first_hour, np.nan)
    f107 = np.full(last_hour - first_hour, np.nan)
    files = {}
    for year in range(first_year, last_year + 1):
        path = directory / f"omni2_{year}.dat"
        table = pd.read_csv(path, sep=r"\s+", header=None, usecols=[0, 1, 2, OMNI2_DST, OMNI2_F107]).to_numpy(float)
        year_hour = epoch_minute(datetime(year, 1, 1, tzinfo=UTC)) // 60
        index = (year_hour + (table[:, 1] - 1) * 24 + table[:, 2] - first_hour).astype(int)
        dst[index] = np.where(table[:, 3] == OMNI2_DST_FILL, np.nan, table[:, 3])
        f107[index] = np.where(np.isclose(table[:, 4], OMNI2_F107_FILL), np.nan, table[:, 4])
        files[path.name] = sha256(path)
    return first_hour, dst, f107, files


def index_features(times, kp, dst_start_hour, dst, f107):
    """Kp, Dst, F10.7 and calendar features for forecast times (list of UTC datetimes)."""
    block = timedelta(hours=3)

    def kp_at(when):
        value = kp.get(when)
        return np.nan if value is None else float(value)

    hours = np.array([epoch_minute(t) // 60 for t in times]) - dst_start_hour

    def hourly(series, offset):
        index = hours + offset
        ok = (index >= 0) & (index < len(series))
        return np.where(ok, series[np.clip(index, 0, len(series) - 1)], np.nan)

    # OMNI2 hour h holds the mean over [h, h + 1); the last one used ends at t - 1 h.
    dst_last = hourly(dst, -2)
    dst_window = np.stack([hourly(dst, -k) for k in range(2, 8)], axis=1)
    days = np.array([(t - timedelta(days=1)).replace(hour=12) for t in times])
    f107_hours = np.array([epoch_minute(d) // 60 for d in days]) - dst_start_hour
    f107_ok = (f107_hours >= 0) & (f107_hours < len(f107))
    day_of_year = np.array([t.timetuple().tm_yday for t in times])
    ut_hour = np.array([t.hour for t in times])
    previous_kp = np.array([[kp_at(t - k * block) for k in range(1, 9)] for t in times])
    return {
        "kp_prev_thirds": previous_kp[:, 0],
        "kp_prev2_thirds": previous_kp[:, 1],
        "kp_max_24h_thirds": nanreduce(np.nanmax, previous_kp),
        "dst_last_nt": dst_last,
        "dst_min_6h_nt": nanreduce(np.nanmin, dst_window),
        "dst_change_3h_nt": dst_last - hourly(dst, -5),
        "f107_prev_day_sfu": np.where(f107_ok, f107[np.clip(f107_hours, 0, len(f107) - 1)], np.nan),
        "doy_sin": np.sin(2 * np.pi * day_of_year / 365.25),
        "doy_cos": np.cos(2 * np.pi * day_of_year / 365.25),
        "ut_sin": np.sin(2 * np.pi * ut_hour / 24),
        "ut_cos": np.cos(2 * np.pi * ut_hour / 24),
    }


def year_blocks(cache_dir, year):
    """Minute blocks for forecast times in (1 Jan year 00:00, 1 Jan year+1 00:00].

    Returns forecast times and two dicts of (blocks, 180) arrays: current and previous window.
    """
    start = datetime(year, 1, 1, tzinfo=UTC)
    end = datetime(year + 1, 1, 1, tzinfo=UTC)
    lead = timedelta(hours=3)
    have_previous = (cache_dir / f"omni_1min_{year - 1}.npz").exists()
    data = load_minutes(cache_dir, start - lead if have_previous else start, end, MINUTE_FIELDS)
    if not have_previous:
        data = {name: np.concatenate([np.full(BLOCK_MINUTES, np.nan, np.float32), x]) for name, x in data.items()}
    blocks = {name: x.astype(float).reshape(-1, BLOCK_MINUTES) for name, x in data.items()}
    current = {name: x[1:] for name, x in blocks.items()}
    previous = {name: x[:-1] for name, x in blocks.items()}
    times = [start + lead * (k + 1) for k in range(len(next(iter(current.values()))))]
    return times, current, previous


def build_table(cache_dir, kp_dir, omni2_dir, first_year, last_year):
    """Return the block table as a pandas DataFrame and its provenance record."""
    import pandas as pd

    kp, kp_files = read_gfz_kp(kp_dir, first_year, last_year)
    dst_start, dst, f107, omni2_files = read_omni2(omni2_dir, first_year, last_year)
    frames = []
    for year in range(first_year, last_year + 1):
        times, current, previous = year_blocks(cache_dir, year)
        frame = pd.DataFrame(window_features(current, previous))
        for name, values in index_features(times, kp, dst_start, dst, f107).items():
            frame[name] = values
        frame.insert(0, "forecast_time_utc", pd.to_datetime(times, utc=True))
        frame["label_kp_thirds"] = [kp.get(t) for t in times]
        frames.append(frame)
    table = pd.concat(frames, ignore_index=True)
    table = table[table["forecast_time_utc"] < pd.Timestamp(TEST_START)]
    table = table[table["label_kp_thirds"].notna()].reset_index(drop=True)
    table["label_kp_thirds"] = table["label_kp_thirds"].astype(int)
    table["label_g1_plus"] = (table["label_kp_thirds"] >= G1_KP_THIRDS).astype(int)
    provenance = {
        "created_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "rows": len(table),
        "first_forecast_utc": table["forecast_time_utc"].min().isoformat(),
        "last_forecast_utc": table["forecast_time_utc"].max().isoformat(),
        "g1_plus_rows": int(table["label_g1_plus"].sum()),
        "label": "GFZ definitive Kp of [t, t + 3 h) >= 14 thirds (5-)",
        "inputs": {
            "omni_1min_cache": json.loads((cache_dir / "provenance.json").read_text(encoding="utf-8"))["files"],
            "gfz_kp": kp_files,
            "omni2": omni2_files,
        },
        "notes": [
            "Previous-block Kp is GFZ definitive, a proxy for the live NOAA estimate.",
            "Dst mixes final, provisional and quick-look Kyoto values as delivered in OMNI2.",
            "Whether OMNI2 F10.7 is observed or adjusted to 1 AU is unverified.",
            "Density, pressure and temperature differ between instruments.",
            "Minute counts are fractions of the window; the OMNI shift leaves about 6 % of minutes empty.",
        ],
        "features": [c for c in table.columns if c not in ("forecast_time_utc", "label_kp_thirds", "label_g1_plus")],
    }
    return table, provenance


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--omni-cache", type=Path, default=Path("data/processed/omni-1min"))
    parser.add_argument("--kp-dir", type=Path, default=Path("data/raw/kp-gfz"))
    parser.add_argument("--omni2-dir", type=Path, default=Path("data/raw/omni2"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/kp-feature-pool"))
    parser.add_argument("--first-year", type=int, default=1998)
    parser.add_argument("--last-year", type=int, default=2025)
    args = parser.parse_args()
    if args.last_year >= TEST_START.year:
        parser.error("2026 is the untouched test period; the analysis table ends in 2025")
    table, provenance = build_table(args.omni_cache, args.kp_dir, args.omni2_dir, args.first_year, args.last_year)
    args.output.mkdir(parents=True, exist_ok=True)
    table.to_parquet(args.output / "blocks.parquet", index=False)
    (args.output / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    print(f"{provenance['rows']} rows, {provenance['g1_plus_rows']} G1+, {len(provenance['features'])} features")
    print(f"Table: {args.output / 'blocks.parquet'}")


if __name__ == "__main__":
    main()
