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
- `processed/omni-1min-test/`: the same minute cache for 2025-2026, built with `--test-period` only for the one-time 2026 test of #44.
- `processed/kp-table-v3/`: `kp-training-v3` table 1998-2025 for `kp-g1-v3`, built by `python -m ml.training.build_kp_table_v3` from the trailing-shift cache; `provenance.json` lists inputs, the shift method and coverage counts.
- `processed/kp-model-v3-validation/report.json`: candidate comparison and threshold of `kp-g1-v3` without the final model.
- `processed/kp-table-v4/`: `kp-training-v4` table 1998-2025 for `kp-g1-v4` (#48), built by `python -m ml.training.build_kp_table_v3 --feature-version kp-features-v4`; the same blocks, counts and labels as `kp-table-v3`, with the 0.95 percentile instead of the plasma maxima.
- `processed/kp-model-v4-validation/`: `report.json`, the candidate comparison and threshold of `kp-g1-v4` without the final model, and `comparison_v3.json`, both models on folds A, B and C (`python -m ml.evaluation.compare_kp_v3_v4`).
- `processed/kp-solar1-agreement-v4/report.json`: label-free SOLAR1 vs OMNI agreement of the maxima and the 0.95 percentiles, June-October 2026 (`python -m ml.evaluation.kp_solar1_agreement_v4`); no Kp file is read.
- `processed/kp-test-2026/report.json`: the one-time 2026 test of `kp-g1-v3` on OMNI and SOLAR1 (`python -m ml.evaluation.kp_test_2026`, plan `ml/evaluation/kp_test_plan_v3_2026.json`); the script refuses to overwrite it. Results: [kp-classifier-v3.md](../docs/data/kp-classifier-v3.md).
