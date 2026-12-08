# TASK-0001 report: Repository foundations

Branch: task/0001-foundations    Commits: c6bfe50 d18009b 6d5771c 4218450 f670bee ea0f567 151fe20 d94eef9 24c7d6b 512ac2f 5bf7bdc (+ this update)    Date: 2026-12-08

## Summary
The repository is now a working monorepo: a FastAPI back end with the agreed `vibecreate`
package layout and import-boundary contracts, a Vite + React front end that shows back-end
health, a `justfile`, a Postgres 16 compose service, CI, and Claude Code project config.
`just setup` and `just check` pass from a fresh clone. All acceptance criteria are met
and CI passes on PR #1. One item was verified indirectly: the rendered page has not been
viewed in a real browser (tests and curl cover it; see the criteria list).

## Files changed
- `.gitignore`, `.gitattributes`, `.editorconfig`, `.env.example` - repository hygiene (req. 2).
- `README.md` - what VibeCreate is, prerequisites, setup and run commands.
- `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version` - uv project, deps,
  Ruff, mypy strict, pytest and import-linter configuration.
- `backend/src/vibecreate/**/__init__.py` - empty packages with one-line responsibility docstrings.
- `backend/src/vibecreate/api/app.py` - `create_app()` factory, `GET /api/v1/health`.
- `backend/src/vibecreate/api/settings.py` - `Settings` (pydantic-settings, reads env / `.env`).
- `backend/tests/test_health.py`, `backend/tests/test_packages.py` - health and importability tests.
- `frontend/` - Vite + React + TS app, ESLint flat config, Prettier, Vitest setup,
  `src/App.tsx` (health display), `src/App.test.tsx`, empty `src/features/*` folders.
- `docker-compose.yml` - Postgres 16, named volume, health check.
- `justfile` - setup, dev, fmt, lint, typecheck, test, boundaries, check, db-up, db-down.
- `.github/workflows/ci.yml` - back-end and front-end jobs mirroring `just check` (+ build).
- `.claude/settings.json`, `.claude/commands/task.md` - Claude Code permissions and `/task`.
- `CLAUDE.md` - Commands line only, updated to the real recipes (`just db-migrate` removed).

## Decisions made
1. **TypeScript pinned to 6.0.x** (`~6.0.3`) instead of the current stable 7.0. The
   typescript-eslint 8.74 peer range is `>=4.8.4 <6.1.0`, and it refuses to run under TS 7
   ("typescript-eslint does not support TS 7.0"). Revisit when typescript-eslint supports
   TS 7 (tracked upstream in typescript-eslint#10940).
2. **oxlint removed.** The current `create-vite` React template ships oxlint; the task
   requires ESLint + Prettier, so oxlint and its config were replaced.
3. **ESLint uses `typescript-eslint` `strictTypeChecked`** plus react-hooks and
   react-refresh recommended configs; `eslint-config-prettier` is last so no rule
   conflicts with Prettier.
4. **`just lint` also checks formatting** (`ruff format --check`, `prettier --check`) so
   unformatted code fails `just check` and CI. `just fmt` also applies Ruff's safe fixes.
5. **`just dev` without `[parallel]`**: apt ships just 1.21. The recipe is a bash script that
   starts uvicorn and vite each in its own process group (`setsid`) and kills both groups on
   Ctrl+C or when either exits. Verified: no uvicorn/vite processes and ports 8000/5173
   free after SIGINT.
6. **Postgres host port configurable** (`127.0.0.1:${POSTGRES_PORT:-5432}`), at the user's
   request, because another local project's container already holds 5432. Default stays
   5432; bound to localhost only.
7. **pnpm pinned** via `"packageManager": "pnpm@12.26.0"` in `frontend/package.json` so CI
   (`pnpm/action-setup`) and local use the same version; pnpm 12 also records this in the
   lockfile.
8. **mypy strict covers `tests/` as well as `src/`** (task required `src/` at minimum).
9. **Health response is a Pydantic model** (`Health`) so it appears in the OpenAPI schema
   that front-end types will later be generated from (ADR-0002).
10. **`.claude/settings.json` pnpm rules list the install command and each script**
    (bare and with `--dir frontend`) rather than `pnpm *`, so arbitrary `pnpm dlx`/`exec`
    still prompts. Git: status, diff, log, show, blame, ls-files, rev-parse,
    `branch --show-current/--list`, `remote -v`, add, commit.

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` (working tree) | pass, exit 0 |
| fresh clone: `just setup` then `just check` | pass, exit 0 (ruff clean, mypy: no issues in 23 files, 2 contracts kept, pytest 19 passed, Vitest 3 passed) |
| `just dev` + `curl localhost:8000/api/v1/health` | `{"status":"ok","version":"0.1.0"}` |
| `curl localhost:5173/api/v1/health` (via Vite proxy) | `{"status":"ok","version":"0.1.0"}` |
| `curl localhost:5173/api/v1/health` with back end stopped | HTTP 502, which the page shows as "Backend: unreachable" |
| SIGINT to `just dev` process group | both servers stopped; no orphans; ports free |
| `just boundaries` with `import vibecreate.packs` in `core/model` | fail, exit 1 (output below) |
| `just boundaries` with `import vibecreate.packs.mechanical` in `packs/fdm` | fail, exit 1 (output below) |
| `POSTGRES_PORT=55432 just db-up`; `docker compose ps` | `vibecreate-postgres-1 Up (healthy) 127.0.0.1:55432->5432/tcp`, PostgreSQL 16.16 |
| `just db-down` | exit 0, no containers left |
| `claude doctor` | no "Invalid settings" section (a scratch copy with a malformed rule was flagged, proving the check reads project settings) |
| `pnpm build` | pass |

### Boundary check: core importing packs (reverted)
```
Core does not import packs, catalog or api BROKEN
Packs are independent of each other KEPT

Contracts: 1 kept, 1 broken.

Core does not import packs, catalog or api
------------------------------------------

vibecreate.core is not allowed to import vibecreate.packs:

-   vibecreate.core.model -> vibecreate.packs (l.2)

error: Recipe `boundaries` failed on line 60 with exit code 1
```

### Boundary check: one pack importing another (reverted)
```
Core does not import packs, catalog or api KEPT
Packs are independent of each other BROKEN

Contracts: 1 kept, 1 broken.

Packs are independent of each other
-----------------------------------

vibecreate.packs.fdm is not allowed to import vibecreate.packs.mechanical:

- vibecreate.packs.fdm -> vibecreate.packs.mechanical (l.2)

error: Recipe `boundaries` failed on line 60 with exit code 1
```

## Acceptance criteria
- [x] `main` has exactly one commit containing CLAUDE.md and docs/ as provided - `abf40d4`
  (amended by the user to set the GitHub no-reply author email; content unchanged).
- [x] `just setup` then `just check` pass from a fresh clone - see table.
- [x] `just dev` serves http://localhost:5173 with "VibeCreate" and "Backend: ok" / "Backend:
  unreachable" - verified by `App.test.tsx` (ok, network failure, 502), by curl of the page
  and of `/api/v1/health` through the proxy (200 when up, 502 when down). **Not viewed in a
  real browser** in this session; please confirm visually.
- [x] `curl localhost:8000/api/v1/health` returns `{"status":"ok","version":"0.1.0"}`.
- [x] Boundary check proven for core->packs and pack->pack - output above, both reverted.
- [x] `just db-up` starts Postgres, `docker compose ps` shows it healthy, `just db-down`
  stops it - verified with `POSTGRES_PORT=55432` because 5432 is in use locally.
- [x] CI workflow passes on the pull request - PR #1, run 48002758930: Back end pass,
  Front end pass. (The first run failed to resolve `astral-sh/setup-uv@v10`; fixed in 5bf7bdc.)
- [x] `claude doctor` reports no settings errors; `/task` is available - doctor clean; a
  headless `claude -p` session in the repo reports `/task` with its description, and it
  appears in this session's skill list.
- [x] Report written with versions of every tool and dependency installed - below.

## Deviations from the task
1. TypeScript 6.0.3 instead of current stable 7.0 (decision 1).
2. Front-end dev dependencies beyond the names in the task, all part of the requested
   ESLint/Prettier/Testing Library setup: `@eslint/js`, `typescript-eslint`,
   `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `eslint-config-prettier`,
   `globals`, `@testing-library/dom` (peer of `@testing-library/react`),
   `@testing-library/jest-dom`. Also `@types/node` and `@vitejs/plugin-react` from the
   Vite template.
3. `POSTGRES_PORT` added to `.env.example` and compose (decision 6, user-approved).
4. `just lint` includes format checks (decision 4).

## Tool and dependency versions
Tools: uv 0.13.13, Python 3.12.3, Node 26.14.0 (LTS), pnpm 12.26.0, just 1.21.0,
Docker 29.10.1, Docker Compose 5.8.1, Claude Code 2.1.339, gh 2.45.0.

Back end (runtime): fastapi 0.165.2, uvicorn[standard] 0.56.0, pydantic 2.14.4
(pydantic-core 2.50.5), pydantic-settings 2.16.4; starlette 1.10.0 (via fastapi).
Back end (dev): pytest 9.2.0, httpx 0.29.0, ruff 0.17.6, mypy 2.4.1, import-linter 2.17.

Front end (runtime): react 19.3.1, react-dom 19.3.1.
Front end (dev): vite 8.4.1, @vitejs/plugin-react 6.3.1, typescript 6.0.3, eslint 10.16.0,
@eslint/js 10.0.1, typescript-eslint 8.74.0, eslint-plugin-react-hooks 7.1.1,
eslint-plugin-react-refresh 0.5.8, eslint-config-prettier 10.1.9, globals 17.15.0,
prettier 3.10.2, vitest 5.1.2, jsdom 31.0.1, @testing-library/react 16.3.3,
@testing-library/dom 10.4.2, @testing-library/jest-dom 8.0.0, @types/react 19.3.3,
@types/react-dom 19.3.0, @types/node 26.6.11.

CI actions: actions/checkout v7, astral-sh/setup-uv v10.4.2 (pinned exactly: it publishes
no floating `v10` tag, which failed the first CI run), pnpm/action-setup v6,
actions/setup-node v7. Postgres image: postgres:16 (16.16).

## Open issues and questions for the thinker
1. pytest shows one warning: Starlette deprecates using `httpx` with its `TestClient` and
   suggests `httpx2`. The task names `httpx`, so it was kept. Switch to `httpx2` in a later
   task? (Requires approving a dependency change.)
2. TypeScript 7: move when typescript-eslint supports it; until then we stay on 6.0.x.
3. `just` from Ubuntu apt is 1.21 (2024). Fine for now; a newer `just` would allow a
   `[parallel]` dev recipe, but the current script works and has no extra requirements.
4. `Bash(git log *)` in Claude settings also allows `git log --output=<file>`, which writes
   a file. Acceptable for a local repo; narrow it if that matters.
5. ADR candidates: TypeScript 6 pin (decision 1) and the format-check-in-lint convention
   (decision 4).
