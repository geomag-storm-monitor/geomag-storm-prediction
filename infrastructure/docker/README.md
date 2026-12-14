# Run the project with Docker

The container runs the historical ML flow and Jupyter. It uses Python 3.12, Java 17, and the pinned dependencies from `ml/training/requirements-kp.txt` and `ml/notebooks/requirements-kp-eda.txt`. The live services have their own images: `ingestion.Dockerfile` for the NOAA collector, `backend.Dockerfile` for the measurement consumer and the HTTP API, and `streaming.Dockerfile` for Spark Structured Streaming (PySpark 4.0.5, Java 17, Kafka connector 4.0.5), started by the [local Compose configuration](../compose/README.md). The simulator has its own image, `simulator.Dockerfile`, run on demand by the same Compose file; the dashboard demo is not containerized.

## Start

Start Docker Desktop, then run this PowerShell command from the repository root.

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --build
```

The `pipeline` service downloads the inputs, builds the table and splits, trains and evaluates `kp-g1-v1`, compares the `v2` candidates, and executes the four notebooks. The `jupyter` service starts after it succeeds. Open the `http://127.0.0.1:8888/tree?token=...` address from the log. The port is published only on this computer. Press `Ctrl+C` to stop.

The first run downloads about 268 MB from `archive.data.noaa.gov` and `datapub.gfz.de`. Later runs skip every step whose output already exists.

Executed notebooks are saved in `data/processed/notebooks/`. Work on those copies; saving outputs into `ml/notebooks/` would change tracked files. The next run replaces the copies.

## Options

Open Jupyter without running the pipeline:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --no-deps jupyter
```

Give Spark more memory than the default `3g` if a step fails with `OutOfMemoryError`:

```powershell
$env:SPARK_DRIVER_MEMORY = "5g"
```

## Files and reruns

The repository is mounted at `/work`. Downloads, tables, and models are written to `data/` and `models/` on this computer and are ignored by Git. Removing containers or images keeps them.

To repeat a step, delete its output and the outputs of the steps after it:

| Step | Output |
|---|---|
| Download | `data/raw/kp-history/manifest.json` |
| Table | `data/processed/kp-history/` |
| Splits | `data/processed/kp-evaluation/` |
| Bz features | `data/processed/kp-bz-features/` |
| Training | `models/kp-g1-v1/` |
| Test | `data/processed/kp-model-v1-test/` |
| `v2` comparison | `data/processed/kp-model-v2-validation/` |

Deleting the manifest removes the pinned input versions; a new download may select newer NOAA files.

## kp-g1-v3

`kp-g1-v3` (#44) was the streaming model before `kp-g1-v4`. It is built from NASA OMNI 1-min and GFZ Kp of 1998-2025 by a separate job. It needs the raw files listed in [data/README.md](../../data/README.md):

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm kp-v3
```

| Step | Output |
|---|---|
| OMNI cache (trailing shift median) | `data/processed/omni-1min/` |
| Table | `data/processed/kp-table-v3/` |
| Candidate comparison | `data/processed/kp-model-v3-validation/` |
| Training | `models/kp-g1-v3/` |

Steps whose output exists are skipped, so delete an output and those after it to repeat a step. The table step refuses a cache built with another shift method. Results and the one-time 2026 test: [kp-classifier-v3.md](../../docs/data/kp-classifier-v3.md).

## kp-g1-v4

The streaming service uses `kp-g1-v4` (#48, plan `ml/training/kp_model_plan_v4.json`): `kp-g1-v3` with the 0.95 percentile instead of the maxima of speed, Ey and pressure, and a threshold that meets the acceptance criteria in every validation fold. It needs the same raw files as `kp-v3`; its step 4 also reads the `kp-v3` table and validation report:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm kp-v4
```

| Step | Output |
|---|---|
| OMNI cache (trailing shift median) | `data/processed/omni-1min/` |
| Table | `data/processed/kp-table-v4/` |
| Candidate comparison | `data/processed/kp-model-v4-validation/report.json` |
| Comparison with `kp-g1-v3` on folds A, B and C | `data/processed/kp-model-v4-validation/comparison_v3.json` |
| Training | `models/kp-g1-v4/` |

No step reads 2026. Results: [kp-classifier-v4.md](../../docs/data/kp-classifier-v4.md).

## Differences from the documented results

Spark runs in local mode here, not on the two-executor cluster described in `docs/data/kp-classifier.md`, so small numeric differences are possible.
