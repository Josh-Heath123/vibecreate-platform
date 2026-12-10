# VibeCreate task runner. Run `just --list` to see all recipes.

backend := "backend"
frontend := "frontend"

# List available recipes
default:
    @just --list

# Install back-end and front-end dependencies
setup:
    uv sync --directory {{backend}}
    pnpm --dir {{frontend}} install

# Start back end (port 8000) and front end (port 5173); Ctrl+C stops both
dev:
    #!/usr/bin/env bash
    set -euo pipefail
    # Each server runs in its own process group so the whole tree (uvicorn reloader,
    # pnpm -> vite) can be stopped together, leaving no orphan processes.
    setsid uv run --directory {{backend}} uvicorn vibecreate.api.app:create_app --factory \
        --reload --app-dir src --host 127.0.0.1 --port 8000 &
    backend_pid=$!
    setsid pnpm --dir {{frontend}} dev &
    frontend_pid=$!
    stop() {
        trap - INT TERM EXIT
        kill -TERM -- "-$backend_pid" "-$frontend_pid" 2>/dev/null || true
        wait 2>/dev/null || true
    }
    trap stop INT TERM EXIT
    # If either server exits, stop the other as well.
    wait -n

# Format back-end and front-end code
fmt:
    uv run --directory {{backend}} ruff format .
    uv run --directory {{backend}} ruff check --fix .
    pnpm --dir {{frontend}} fmt

# Lint (and check formatting of) back end with Ruff and front end with ESLint + Prettier
lint:
    uv run --directory {{backend}} ruff check .
    uv run --directory {{backend}} ruff format --check .
    pnpm --dir {{frontend}} lint
    pnpm --dir {{frontend}} fmt:check

# Type-check back end with mypy --strict and front end with tsc --noEmit
typecheck:
    uv run --directory {{backend}} mypy
    pnpm --dir {{frontend}} typecheck

# Run back-end (pytest) and front-end (Vitest, single run) tests; Docker tests excluded
test:
    uv run --directory {{backend}} pytest
    pnpm --dir {{frontend}} test

# Run the back-end tests that need Docker and the sandbox images (`just cad-image`, `just firmware-image`)
test-docker:
    uv run --directory {{backend}} pytest -m docker

# Check import boundaries between core, packs, catalog and api
boundaries:
    uv run --directory {{backend}} lint-imports

# Run every quality check: lint, typecheck, boundaries, test
check: lint typecheck boundaries test

# Build the CAD sandbox image (build123d, trimesh)
cad-image:
    docker build -t vibecreate-cad:latest infra/images/cad

# Generate R1's enclosure in the CAD sandbox; prints findings and the STEP/STL paths
cad-r1 profile="generic_bedslinger_220":
    uv run --directory {{backend}} python scripts/cad_r1.py --profile {{profile}}

# Build the firmware sandbox image (PlatformIO, ESP32 and native platforms, allowlisted libraries)
firmware-image:
    docker build -t vibecreate-firmware:latest infra/images/firmware

# Generate, compile and host-test R3's firmware (two servos) in the firmware sandbox
fw-r3:
    uv run --directory {{backend}} python scripts/fw.py r3

# Generate, compile and host-test R2's firmware (I2C sensor) in the firmware sandbox
fw-r2:
    uv run --directory {{backend}} python scripts/fw.py r2

# Start local services (Postgres) and wait until healthy
db-up:
    docker compose up -d --wait

# Stop local services (data is kept in the named volume)
db-down:
    docker compose down
