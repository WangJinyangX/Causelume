# Causelume contributor instructions

## Scope and workflow

- Keep changes focused on the current task. Preserve existing work and obtain review for behavioral, deployment, data or release changes before merging to `main`.
- Follow [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Keep actual credentials, local `.env`, runtime data, private maintenance records and personal paths outside tracked files, build contexts and published artifacts.
- Do not alter historical release tags or Flyway migrations. Add migrations when needed and verify compatible upgrade, restoration and rollback conditions before modifying existing data. An old image alone is not a database rollback.
- The default `compose.yaml` uses published images. Local source builds explicitly combine it with `deploy/compose/build.yaml`; Linux production commands use `--project-directory .` and `deploy/compose/production.yaml` plus `deploy/compose/observability.yaml`. See [README](README.md), [operations](docs/operations.md) and [production setup](docs/production-setup.md).

## Design boundaries

- Java owns the API, durable task state, permissions, database transactions, incident workflows and model budget. Keep team scopes, human recovery confirmation and concurrency checks at these boundaries.
- Python Agent performs read-only observation, freezes evidence before diagnosis, and distinguishes actual model calls from offline or unavailable evidence. Do not grant model tools production write privileges or automatic recovery actions.
- Frontend uses ES modules and the backend's API contracts. Keep user/session state isolated and accessible; tests must use synthetic data.
- Keep component-specific Dockerfiles with their source, and deployment overlays/configuration under `deploy/`. Update related consumers, test fixtures, CI, deployment and recovery guidance when moving files.

- Keep release metadata, image identity, source collection and their tests in `scripts/release/`. The operational rollout command `scripts/release.sh` runs against an existing deployment.

## Validation and delivery

- Backend: `mvn -f backend/pom.xml verify`; Agent: `python -m unittest discover -s agent -p "test*.py"`; frontend: `npm --prefix frontend run test:unit` and `npm --prefix frontend test`. Run impacted contract, deployment and recovery checks from the documented entry points in isolated environments. Do not use the daily database or real production notifications for tests.
- For investigation changes, verify the evidence, permissions, tool contracts, offline/model boundary and human approval. For changes to release paths or deployment, verify actual candidate content, immutable image identity, source materials, safe recovery and public installation before publishing.
- Do not weaken required checks or treat fixtures as real model or production acceptance. State validation results and limits accurately in the PR. Actual paid calls, production changes, publication and destructive cleanup require explicit authorization.
