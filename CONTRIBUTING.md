# Contributing

These conventions keep changes understandable and reviewable. They apply to people and agents working in this repository. Do not include secrets, large generated artifacts, or private data in issues, commits, or pull requests.

## Issues

- Use an issue for a bug, feature, or substantial work that benefits from tracking. Choose a descriptive title and use the relevant template.
- Describe the problem or desired outcome, relevant context, and how completion can be verified. For a bug, include reproduction steps, expected and actual behavior, and relevant environment details.
- For data or model work, include the source, time range, target, forecast horizon, and metrics when known. Clearly mark unresolved decisions; do not assume G1+ and Dst thresholds are equivalent.
- Create an issue for every task before implementation. Link related issues or pull requests when useful.

## Branches

For every task, create a focused branch from the intended base branch after creating its issue, and make the changes on that branch. Include the issue number in a short lowercase branch name with hyphens, for example `feature/42-noaa-ingestion`, `fix/43-missing-timestamps`, or `docs/44-setup-guide`. For Codex-created branches, use the `codex/` prefix, for example `codex/42-noaa-ingestion`. Never include secrets in branch names.

## Commits

Split the work into small, logical commits. Use Conventional Commits: `<type>(<optional scope>): <short imperative description>`. The scope is optional and can name a module, such as `ingestion`, `streaming`, or `dashboard`. Reference the task's issue number in every commit message, for example `Refs #42` in the body. Use the body for context when needed.

Common types: `feat` for a feature, `fix` for a bug fix, `docs` for documentation, `test` for tests, `refactor` for behavior-preserving restructuring, `build` for build or dependency changes, `ci` for automation, and `chore` for other maintenance. Examples:

```text
feat(ingestion): validate NOAA timestamps

Refs #42
```

For a breaking change, use `!` after the type or scope and explain the impact and migration in the commit body or pull request. Never commit secrets, local runtime state, checkpoints, or large generated data or model artifacts.

## Pull requests

- Open a focused pull request from the task branch. Keep its title and description concise, and complete the pull request template.
- Explain the problem and behavior change and describe how the change was tested. State explicitly if checks could not be run.
- Include `Closes #<issue-number>` in the pull request description for the task's issue, so GitHub closes it when the pull request is merged into the default branch. For an issue in another repository, use `Closes owner/repository#<issue-number>`.
- Note changes to data contracts, model behavior, migrations, configuration, or operational requirements when applicable. Include screenshots for meaningful visual changes.
- Run checks relevant to the change before requesting review. Address review feedback and keep the description current when the scope changes.
- Prefer review and passing checks before merging when the repository has reviewers and CI configured. These conventions do not themselves configure GitHub protections or CI.
