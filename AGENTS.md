# Agent instructions

The project is intended to analyze solar wind measurements, train a model on historical data, and provide near-real-time predictions and alerts. The repository is a skeleton, not a claim that services are operational. Preserve module responsibilities and the user's decisions. Consult `ARCHITECTURE.md` and `SECURITY.md` for the system design and security guidance; update them when relevant changes are made.

## Domain rules

- The prediction target, label source, and forecast horizon remain undecided. Do not equate NOAA G1+ (a Kp-based scale) with Dst ≤ −50 nT. Do not present predictions as observations or official NOAA alerts.
- Use UTC, explicit units, and data provenance. Distinguish measurement, processing, and forecast times. Missing, delayed, and stale measurements must remain visible.
- Explicitly label simulated data and preserve that label throughout the pipeline.

## Data, models, and development

- Put contracts in `packages/contracts` and shared feature transformations in `packages/features`. Check batch and streaming consistency on the same data, including window boundaries, missing values, and late events.
- Preserve time order during validation and avoid future data leakage. Document sources, licenses, splits, horizon, metrics, and model version.
- Do not commit large datasets, generated models, runtime data, checkpoints, or secrets. Small, documented test samples are allowed.
- Before making changes, read the instructions in the target directory and the relevant contracts. Local AGENTS.md files supplement these root rules.
- Keep changes within the task's scope. Document configuration, startup, and contract changes. Add appropriate tests, run relevant checks, and do not claim behavior that has not been verified.
- Follow `CONTRIBUTING.md` and the GitHub templates when preparing issues, commits, and pull requests. Creating a commit, pull request, or issue requires an instruction or authorization to do so.
- For each task, follow the issue → task branch → small logical commits → pull request workflow in `CONTRIBUTING.md`. Reference the issue in every commit and include a closing keyword in the concise pull request description.
- All agents must avoid agent-specific names and prefixes in branch names, and agent-specific names, prefixes, attribution, and signatures in commit messages and pull request titles and descriptions. When creating a pull request, request a review from another eligible repository collaborator; report if a reviewer cannot be requested.
