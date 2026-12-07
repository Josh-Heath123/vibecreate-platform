# TASK-0001: Repository foundations
Phase: 0   Depends on: none   Size: M

## Objective
Turn the empty repository into a working monorepo skeleton with tooling, quality checks,
CI and the agreed folder structure, so every later task starts from a runnable, tested
base. After this task, `just check` passes and `just dev` shows a front-end page that
reports the back end's health. No product features.

## Context
- Read first: `CLAUDE.md`, `docs/vision.md`, `docs/architecture.md`, `docs/pack-interface.md`.
- Decisions: ADR-0001 (web app), ADR-0002 (stack and monorepo), ADR-0006 (core and packs).
- Environment: Ubuntu 24.04 under WSL 2 on Windows 11. Repo lives in the Linux file
  system (`~/code/vibecreate`). Docker Desktop with WSL integration. Memory is limited
  (WSL capped at 6 GB): do not leave long-running processes behind.

## Requirements

### 1. Commit what already exists (on `main`)
1. Make the first commit on `main` with `CLAUDE.md` and the `docs/` folder exactly as
   provided: `docs: add Claude Code instructions and architecture docs`.
2. Then create branch `task/0001-foundations` for everything else in this task.

### 2. Repository hygiene
1. `.gitignore` covering Python (`.venv`, `__pycache__`, caches), Node (`node_modules`,
   `dist`), editors, OS files, `.env` and `.env.*` (but not `.env.example`).
2. `.gitattributes` with `* text=auto eol=lf` (the repo is edited from Windows tools).
3. `.editorconfig` (UTF-8, LF, final newline, 4 spaces for Python, 2 for TS/JSON/YAML/MD).
4. `.env.example` listing variables with placeholder values and comments:
   `ANTHROPIC_API_KEY`, `DATABASE_URL`, `VIBECREATE_ENV` (development|test|production).
5. `README.md`: what VibeCreate is (2 lines, link to docs/vision.md), prerequisites
   (WSL 2 Ubuntu, Docker, uv, Node LTS + pnpm, just), setup and run commands.

### 3. Back end (`backend/`)
1. A uv project, Python 3.12, package `vibecreate` in `backend/src/vibecreate/`
   (src layout), lockfile committed.
2. Empty packages, each with an `__init__.py` holding a one-line module docstring that
   states its responsibility (from docs/architecture.md):
   - `core/`, `core/model/`, `core/packs/`, `core/validation/`, `core/ai/`, `core/jobs/`, `core/storage/`
   - `packs/`, `packs/mechanical/`, `packs/fdm/`, `packs/electronics/`, `packs/firmware/`,
     `packs/app/`, `packs/procurement/`, `packs/guide/`, `packs/safety/`
   - `catalog/`, `api/`
3. `api/app.py`: a FastAPI application factory `create_app()` with one route
   `GET /api/v1/health` returning `{"status": "ok", "version": "<package version>"}`.
   Configuration via `pydantic-settings` reading environment variables (no secrets in code).
4. Dependencies allowed (runtime): `fastapi`, `uvicorn[standard]`, `pydantic`,
   `pydantic-settings`. Dev: `pytest`, `httpx`, `ruff`, `mypy`, `import-linter`.
   Use current stable versions; record them in the report. Add nothing else.
5. Ruff configured for lint and format (line length 100; enable at least E, F, I, B, UP,
   SIM, RUF). mypy `strict = true` for `src/`.
6. import-linter contracts in `backend/pyproject.toml`:
   - `vibecreate.core` must not import `vibecreate.packs`, `vibecreate.catalog`, `vibecreate.api`.
   - Each pack is independent of every other pack (independence contract over all
     `vibecreate.packs.*` modules).
7. Tests in `backend/tests/`: health endpoint returns 200 and the expected body; a test
   that every package listed in 3.2 is importable.

### 4. Front end (`frontend/`)
1. Vite + React + TypeScript project managed with pnpm, lockfile committed.
2. `tsconfig` with `strict: true` and `noUncheckedIndexedAccess: true`.
3. ESLint (flat config) and Prettier configured; no conflicting rules.
4. `src/features/` folder with empty subfolders (each with a `.gitkeep`): chat, system,
   viewer, wiring, bom, software, guide, review.
5. The single page shows the heading "VibeCreate" and the back-end health: "Backend: ok"
   when `/api/v1/health` succeeds, "Backend: unreachable" otherwise. Vite dev server
   proxies `/api` to `http://localhost:8000`.
6. Vitest + Testing Library + jsdom; one test that renders the page with a mocked fetch
   and checks both the ok and unreachable states.
7. Do not add Tailwind, TanStack Query, three.js or a router yet.

### 5. Local services
`docker-compose.yml` with one service: Postgres 16 (named volume, port 5432, credentials
from `.env` with safe local defaults matching `.env.example`). Not yet used by the code.

### 6. Task runner (`justfile` at the root)
Recipes, each with a one-line comment:
- `setup`: install back-end and front-end dependencies.
- `dev`: start the back end (uvicorn, reload, port 8000) and the front end (port 5173)
  together; Ctrl+C stops both, leaving no orphan processes.
- `fmt`: format both.
- `lint`: Ruff check + ESLint.
- `typecheck`: mypy + `tsc --noEmit`.
- `test`: pytest + Vitest (run once, not watch mode).
- `boundaries`: import-linter.
- `check`: lint, typecheck, boundaries, test; non-zero exit on any failure.
- `db-up` / `db-down`: start/stop docker compose services.
If `just` is not installed, stop and ask the user to run `sudo apt install -y just`.

### 7. Continuous integration
`.github/workflows/ci.yml`, on pull requests and pushes to `main`: a back-end job
(set up uv and Python 3.12, sync, ruff, mypy, import-linter, pytest) and a front-end job
(set up Node LTS and pnpm, install with frozen lockfile, lint, typecheck, test, build).

### 8. Claude Code project configuration
1. `.claude/settings.json`: allow without asking `just` recipes, `uv run`, `uv sync`,
   `pnpm` scripts/install, and read-only git commands plus `git add`/`git commit`;
   deny reading `.env` and `.env.*` files except `.env.example`. Use the current
   settings syntax and confirm `claude doctor` reports no settings errors.
2. `.claude/commands/task.md`: a custom command so `/task TASK-0002` means "read
   docs/tasks/TASK-0002*.md and CLAUDE.md, implement the task on a branch named
   task/<number>-<name>, run `just check`, write the report from docs/reports/TEMPLATE.md".
   Confirm the command is listed in Claude Code.
3. In `CLAUDE.md`, change only the Commands line to match the recipes you created (remove
   `just db-migrate`). No other edits to CLAUDE.md.

### 9. Finish
1. Commit in logical steps with Conventional Commits.
2. If a GitHub remote `origin` exists, push the branch and open a pull request titled
   `TASK-0001: Repository foundations` with the report summary as the body. If not, say so.
3. Write `docs/reports/TASK-0001-report.md` from the template and commit it.

## Constraints
- No product logic, data models, database code, AI calls, CAD or firmware code.
- No dependencies beyond those listed. If something seems necessary, stop and ask.
- Everything must work from the WSL Linux file system; no Windows-only paths or scripts.

## Acceptance criteria
- [ ] `main` has exactly one commit containing CLAUDE.md and docs/ as provided.
- [ ] `just setup` then `just check` pass from a fresh clone.
- [ ] `just dev` serves http://localhost:5173 showing "VibeCreate" and "Backend: ok";
      with the back end stopped the page shows "Backend: unreachable".
- [ ] `curl localhost:8000/api/v1/health` returns `{"status":"ok","version":...}`.
- [ ] Boundary check proven: temporarily add `import vibecreate.packs` inside a core
      module, show `just boundaries` failing (paste output in the report), then revert.
      Same for one pack importing another.
- [ ] `just db-up` starts Postgres and `docker compose ps` shows it healthy; `just db-down` stops it.
- [ ] CI workflow passes on the pull request (or, without a remote, the workflow file is
      valid YAML and its steps mirror `just check`).
- [ ] `claude doctor` reports no settings errors; `/task` is available.
- [ ] Report written with versions of every tool and dependency installed.

## Testing requirements
Back end: health test, importability test. Front end: render test with mocked fetch for
both states. Boundary contracts in import-linter. All run by `just check`.

## Out of scope
Database schema, Alembic, pint, SQLAlchemy, Tailwind, TanStack Query, three.js, any
pack logic, authentication, deployment, Docker images for sandboxes.
