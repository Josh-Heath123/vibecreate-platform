# VibeCreate - instructions for Claude Code

VibeCreate is a general-purpose AI product-engineering platform. A domain-agnostic
core (project model, change sets, validation, AI orchestration) is extended by
capability packs (mechanical, FDM, electronics, firmware, app, procurement, guide,
safety). Read docs/vision.md, docs/architecture.md and docs/project-model.md before
your first change in a session.

## Your role
You are the implementer. Architecture is decided in docs/architecture.md and
docs/decisions/. Do not redesign it. If a task seems to need a new technology,
dependency, package, or a change to core entity types, stop and say so in your
report instead of doing it.

## How to work on a task
1. Read the task file in docs/tasks/ completely.
2. Inspect the existing code it touches before changing anything. Reuse what works.
3. Work on a branch: task/<number>-<short-name>.
4. Make the smallest change that meets the acceptance criteria.
5. Add or update tests for every behaviour you change.
6. Run `just check` (lint, types, tests). Everything must pass.
7. Write docs/reports/<task>-report.md using docs/reports/TEMPLATE.md.
8. Commit with Conventional Commits (feat:, fix:, chore:, docs:, test:).

## Boundaries
- core/ must never import from packs/. Nothing product-specific goes in core/.
- Packs never import each other; they exchange data only through the project model.
- Only core.model applies changes to project state. AI code returns change sets.
- All physical quantities carry units (pint). No bare floats for mm, V, A, N.
- Safety rules live in packs/safety and docs/safety-policy.md, never only in prompts.
- CAD and firmware builds run only inside the sandbox containers.

## Stack
Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, pint, pytest, Ruff,
mypy --strict. TypeScript strict, React, Vite, pnpm, TanStack Query, three.js
(react-three-fiber), Vitest, Playwright. Postgres 16. build123d for CAD.
PlatformIO for firmware.

## Commands
just setup | just dev | just check | just lint | just typecheck | just test | just boundaries | just fmt | just db-up | just db-down

## Never
- Commit secrets or .env files.
- Disable, skip or weaken a test to make it pass.
- Rewrite working code that the task does not mention.
- Generate wiring for mains voltage or remove a safety check.
