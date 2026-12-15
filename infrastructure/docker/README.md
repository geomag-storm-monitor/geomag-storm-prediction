# Run the project with Docker

The container runs the historical ML flow and Jupyter. It uses Python 3.12, Java 17, and the pinned dependencies from `ml/training/requirements-kp.txt` and `ml/notebooks/requirements-kp-eda.txt`. The live services have their own images: `ingestion.Dockerfile` for the NOAA collector, `backend.Dockerfile` for the measurement consumer and the HTTP API, and `streaming.Dockerfile` for Spark Structured Streaming (PySpark 4.0.5, Java 17, Kafka connector 4.0.5), started by the [local Compose configuration](../compose/README.md). The simulator has its own image, `simulator.Dockerfile`, run on demand by the same Compose file; the dashboard demo is not containerized.

## Start

Start Docker Desktop, then run this PowerShell command from the repository root.

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --build
```

The `pipeline` service builds the `kp-g1-v4` model used by streaming (#48, plan `ml/training/kp_model_plan_v4.json`) and executes the [EDA notebook](../../ml/notebooks/kp_training_eda.ipynb) and the [results notebook](../../ml/notebooks/kp_model_v4_results.ipynb). It needs the NASA OMNI 1-min and GFZ Kp files of 1998–2025 listed in [data/README.md](../../data/README.md); it downloads nothing and never reads 2026. The `jupyter` service starts after it succeeds. Open the `http://127.0.0.1:8888/tree?token=...` address from the log. The port is published only on this computer. Press `Ctrl+C` to stop.

Later runs skip every step whose output already exists; the notebooks are executed again. The results notebook fits the chosen candidate on each validation fold again (about a minute) for its precision–recall and threshold plots, and stops if the scores differ from the report.

Executed notebooks are saved in `data/processed/notebooks/`. Work on those copies; saving outputs into `ml/notebooks/` would change tracked files. The next run replaces the copies.

## Options

Open Jupyter without running the pipeline:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml up --no-deps jupyter
```

Give Spark more memory than the default `4g` if a step fails with `OutOfMemoryError`:

```powershell
$env:SPARK_DRIVER_MEMORY = "5g"
```

## Files and reruns

The repository is mounted at `/work`. Downloads, tables, and models are written to `data/` and `models/` on this computer and are ignored by Git. Removing containers or images keeps them.

To repeat a step, delete its output and the outputs of the steps after it:

| Step | Output |
|---|---|
| OMNI cache (trailing shift median) | `data/processed/omni-1min/` |
| Table | `data/processed/kp-table-v4/` |
| Candidate comparison | `data/processed/kp-model-v4-validation/report.json` |
| Training | `models/kp-g1-v4/` |
| Notebooks (executed on every run) | `data/processed/notebooks/kp_training_eda.ipynb`, `kp_model_v4_results.ipynb` |

The comparison of `kp-g1-v4` with `kp-g1-v3` on folds A, B and C needs the `kp-v3` table and validation report below. It writes `data/processed/kp-model-v4-validation/comparison_v3.json`:

```powershell
docker compose -f infrastructure/compose/compose.ml.yaml run --rm --no-deps pipeline python -m ml.evaluation.compare_kp_v3_v4
```

Results: [kp-classifier-v4.md](../../docs/data/kp-classifier-v4.md). The `kp-g1-v1` flow on NOAA DSCOVR (#13–#28) was removed in #50; its code is in commit `9767d3e` and its results in [kp-classifier.md](../../docs/data/kp-classifier.md).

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

## Train v4 on Spark Standalone

Use the existing `data/processed/kp-table-v4/` with both `training.parquet` and `provenance.json`. If it is missing, build the OMNI cache and v4 table using the first two steps of the standard pipeline. The cluster job reads only the resulting 1998–2025 table. It compares all v4 candidates on the three chronological folds, applies the v4 threshold rule, refits the chosen model, and saves it separately from the model used by streaming.

From the repository root with Docker Desktop running:

```powershell
docker compose -f infrastructure/compose/compose.ml-cluster.yaml build trainer
docker compose -f infrastructure/compose/compose.ml-cluster.yaml up --no-build --abort-on-container-exit --exit-code-from trainer
docker compose -f infrastructure/compose/compose.ml-cluster.yaml down
```

The master and driver run in separate containers. Two worker containers on the same host each supply two cores and 1 GiB of executor memory. The driver uses 2 GiB of heap. Allow additional memory in Docker Desktop for the OS, JVM overhead, and Python. Spark uses four as its default parallelism and four for SQL shuffles. Actual task counts vary by stage. The services use a separate Compose project and publish no ports. [Spark Standalone documentation](https://spark.apache.org/docs/4.0.0/spark-standalone.html)

Each invocation creates a new directory under `data/processed/kp-cluster/v4-*/`. Docker shutdown leaves these files on the host:

| File | Contents |
|---|---|
| `runtime.json` | Spark version and master, elapsed seconds including Spark startup and shutdown, configured parallelism, successful fit tasks by executor, and the number of completed fit stages grouped by task count. The task counts represent the partitions scheduled for each stage. |
| `model/selection.json` | Input checksums, timings and scores for the candidates, validation metrics and threshold per plan, and final training row count. |
| `model/pipeline/` | Fitted MLlib pipeline for this run. |

The trainer reports failure if fewer than two remote executors complete a fit task. In the runtime report, `fit_stages_with_tasks_on_multiple_executors` counts stage attempts where work went to more than one executor. This excludes validation predictions and model saves. The local training command still defaults to `local[4]` and accepts `--master` for explicitly selecting a Spark master.

The driver loads the prepared Parquet into pandas, defines the chronological splits, and calculates metrics. Spark executors do the MLlib fitting and scoring. This job measures training on a prepared table. The OMNI ETL remains a separate job.

### Verification on 15 December 2026

The Compose build succeeded. Spark 4.0.5 started one master and two worker containers on Docker Desktop with four logical CPUs and about 7.7 GiB of RAM available to Docker. The input was the v4 table with 81,815 blocks from 1998–2025. A snapshot of the Spark event log during validation showed 298 successful fit tasks on each worker and 149 fit stages with tasks on both. All three logistic regressions and the first GBT candidate completed their three validation folds.

During the next GBT fit, Spark reported executor task failures and Docker Desktop began returning HTTP 500. The Windows C: volume reported zero free bytes. The run did not produce a final model or runtime report. After making disk space available and restoring access to Docker Desktop, rerun the commands above to measure a complete run and obtain the validation report. See the [previous local v4 results](../../docs/data/kp-classifier-v4.md) for the existing validation metrics.
