# VibeCreate

VibeCreate is a general-purpose, AI-assisted product engineering environment.
Describe a product and it produces a checked build package: CAD, wiring, firmware, BOM and build guide.
See [docs/vision.md](docs/vision.md).

## Prerequisites

- Windows 11 with WSL 2 running Ubuntu 24.04. Keep the repository in the Linux file
  system (for example `~/code/vibecreate`), not under `/mnt/c`.
- [Docker Desktop](https://docs.docker.com/desktop/) with WSL integration enabled.
- [uv](https://docs.astral.sh/uv/) (installs and manages Python 3.12 for the back end).
- Node.js LTS and [pnpm](https://pnpm.io/) (the version is pinned in `frontend/package.json`;
  `corepack enable` will pick it up).
- [just](https://just.systems/): `sudo apt install -y just`.

## Setup

```bash
git clone git@github.com:Josh-Heath123/vibecreate-platform.git vibecreate
cd vibecreate
cp .env.example .env   # then edit values as needed; never commit .env
just setup             # install back-end and front-end dependencies
just check             # lint, type-check, import boundaries and tests
```

## Run

```bash
just dev       # back end on http://localhost:8000, front end on http://localhost:5173
just db-up     # start Postgres 16 in Docker (not used by the code yet)
just db-down   # stop it
```

If port 5432 is already in use, set `POSTGRES_PORT` in `.env` (see `.env.example`).

`just dev` serves the page at http://localhost:5173, which shows the back-end health.
Press Ctrl+C to stop both servers. Run `just` to list every recipe.

## Layout

- `backend/` - Python 3.12 FastAPI app, package `vibecreate` (core, packs, catalog, api).
- `frontend/` - React + TypeScript app built with Vite.
- `docs/` - vision, architecture, decisions (ADRs), tasks and reports.
