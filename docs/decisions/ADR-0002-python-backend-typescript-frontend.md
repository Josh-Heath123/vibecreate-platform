# ADR-0002: Python back end, TypeScript front end, monorepo

Status: Accepted (2026-12-07)

## Context
The CAD kernel (build123d/OpenCascade), mesh tools, units and PlatformIO are Python-first.
The interactive 3D interface is best built with TypeScript and three.js.

## Decision
One monorepo. Back end: Python 3.12, uv, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic,
pint, pytest, Ruff, mypy --strict. Front end: TypeScript strict, React, Vite, pnpm,
TanStack Query, react-three-fiber, Vitest, Playwright. Postgres 16. `just` as task runner.
TypeScript API types generated from OpenAPI.

## Consequences
Two toolchains to maintain; one source of truth for schemas (Pydantic).
