# Data

Document data provenance, formats, units, licenses, and acquisition methods here. `samples/` is intended only for small samples that may be stored in the repository.

Store raw datasets, Parquet archives, checkpoints, and generated models outside the repository or in ignored directories. See the [Kp data plan](../docs/data/kp-data-sources.md) for sources, labels, and the first training table. The [source survey](../docs/data/kp-source-survey.md) describes the NASA OMNI 5-min and 1-min files in `data/raw/omni/`, the NOAA real-time ACE lists in `data/raw/ace-rtsw/`, the NOAA SOLAR1 MAG and SWiPS files in `data/raw/solar1/` and the NASA IMAP MAG and SWAPI files in `data/raw/imap/` used for the source comparisons.

Ignored local inputs for the Kp feature analysis (#45). Each raw directory records checksums (`SHA256SUMS`, for 1-min OMNI `SHA256SUMS_1min`) and the download time:

- `raw/omni/omni_minYYYY.asc`: NASA OMNI HRO 1-min, 1998-2026, from `https://spdf.gsfc.nasa.gov/pub/data/omni/high_res_omni/monthly_1min/` yearly files. Time tags are bow-shock arrival times.
- `raw/kp-gfz/Kp_defYYYY.wdc`: GFZ definitive Kp, 1998-2026, CC BY 4.0 (Matzka et al., 2021, doi:10.5880/Kp.0001).
- `raw/omni2/omni2_YYYY.dat` and `omni2.text`: NASA OMNI2 hourly, 1998-2026, used for Dst and F10.7.
- `processed/omni-1min/`: minute values of 1998-2025 at L1 measurement time built by `python -m ml.training.omni_sources` with a trailing 61-minute median of the bow-shock shift; `provenance.json` records input checksums, the time rule and shift method, units and coverage. 2026 is the test period of #44: it is built only with `--test-period` into another directory.
- `processed/omni-1min-centered/`, `omni-1min-trailing/`, `omni-1min-record/`: the same cache per shift method, for reproducing #45 (centred) and the review checks (`python -m ml.evaluation.kp_review_checks`, report in `processed/kp-review-checks/`).
- `processed/kp-feature-pool/`: 3-hour block table 1998-2025 with the candidate feature pool and the GFZ label, built by `python -m ml.evaluation.kp_feature_pool`; `provenance.json` lists input checksums, features and caveats. 2026 is refused as the test period.
