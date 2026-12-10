# TASK-0007: Sandbox scratch space, PlatformIO smoke test, layered pack settings
Phase: 0 (hardening after spikes B and C, production code)   Depends on: TASK-0006   Size: M

## Objective
Remove the last two sandbox workarounds from the firmware spike and pin the PlatformIO
behaviour they rely on: jobs get a declared scratch tmpfs instead of building under
`/out`, and a smoke test checks every PlatformIO internal the firmware image depends on,
so a PlatformIO upgrade fails loudly instead of breaking jobs quietly. Also give pack user
settings (printer profiles first) one home: app-level settings with a per-project
override. If something does not work as specified, stop and record it in the report.

## Context
- Read: `docs/safety-policy.md`, `docs/pack-interface.md`, ADR-0008, the TASK-0004 and
  TASK-0005 reports (sandbox and PlatformIO sections), `infra/images/firmware/`.
- Inspect `core/jobs` (`JobSpec`, the Docker runner, the fake runner), the firmware job
  and `packs/fdm` profile loading before changing them.
- Thinker decisions: TASK-0005 Q6 (scratch tmpfs size and exec flag, replacing builds
  under `/out`); TASK-0004 Q5 (settings at app level for now with a per-project override;
  per-user settings come later with authentication).

## Requirements

### 1. Scratch space in `JobSpec` (core)
1. `JobSpec.scratch: ScratchSpec | None = None`, with `size` (an Information quantity or
   the unit `JobSpec` already uses for memory, whichever is consistent) and
   `exec: bool = False`.
2. The Docker runner mounts it as a tmpfs at the fixed path `/scratch`, owned by the job
   user, always `nosuid,nodev`, and `noexec` unless `exec` is true. `/out` and `/tmp`
   stay as they are; `/out` gains `noexec` if it does not already have it (report if that
   breaks anything).
3. A scratch size larger than the job's memory limit is rejected before the job starts
   (tmpfs uses job memory). The fake runner honours the same fields for unit tests.
4. Docker tests: writing past the scratch size fails; executing a file from scratch fails
   with `exec=False` and succeeds with `exec=True`; scratch contents are gone after the
   job; a job without scratch has no `/scratch`.

### 2. Firmware job uses scratch
1. The firmware job builds and tests in `/scratch` (with `exec=True`), sets `TMPDIR` to a
   directory inside `/scratch`, and copies only the declared outputs to `/out`.
2. Size the scratch from measured use (report peak use for R2 and R3 and the size chosen).
3. Output artefacts and the deterministic source archive hash are unchanged by the move
   (test).

### 3. PlatformIO internals smoke test
A Docker-marked test that runs a check script inside the firmware image through
`run_job`, with exactly the flags and `JobSpec` the firmware job uses (network none,
read-only root, same scratch, same environment). Each check is a separate, named
assertion whose failure message names the assumption and says "PlatformIO or image
change?". It checks directly, not by inference from a successful build:
1. **Versions**: PlatformIO Core, each platform, toolchain and framework package, and
   each allowlisted library match the pinned versions recorded in the image (a version
   manifest written at image build time).
2. **Writable home**: the PlatformIO home the job uses is writable, and its `packages`,
   `platforms` and `lib` entries are symlinks resolving to the image's pre-installed
   read-only directories.
3. **Lock files**: the lock files PlatformIO creates during `pio run` and `pio test` are
   created inside the writable home (list the expected names; fail if they appear
   anywhere else or not at all).
4. **Unity**: after `pio test -e native`, Unity exists in `.pio/libdeps/<env>` as a copy
   (a real directory, not a symlink) of the pre-installed package, and nothing was
   downloaded.
5. **esptool scratch**: esptool's PyInstaller bundle extracts into `$TMPDIR`. Check it
   both ways: it runs with `TMPDIR` on the exec scratch, and fails with `TMPDIR` pointed
   at a `noexec` directory.
6. **No network**: `pio run` and `pio test` succeed with network none, and their output
   contains no download or install lines (match PlatformIO's own wording; record it).
Run it in the CI Docker job and add `just fw-smoke`. Document each assumption and how to
update it after an upgrade in `infra/images/firmware/README.md`.

### 4. Layered pack settings (core + fdm, TASK-0004 Q5)
1. Core `settings` module: a pack registers a settings kind with
   `registrar.settings_kind(name, schema)` (a Pydantic model). Settings are resolved in
   layers, highest first: project override, app settings, pack-shipped defaults.
2. App layer: JSON files under a configurable settings root (backend settings, default
   `var/settings/`, git-ignored), one file per item: `<kind>/<id>.json`. Project layer:
   an in-memory read-only mapping supplied by the caller (persistence will store it per
   project later). Pack defaults: files shipped in the pack.
3. `resolve(kind, id)` and `list(kind)` (merged, project wins). Invalid files give
   findings naming the file, never exceptions.
4. Validators and generators read settings through a read-only view passed in their
   existing context; they never read files themselves. If the context design makes that
   awkward, stop and describe it.
5. `packs/fdm` moves printer profiles to a settings kind (the two generic examples become
   pack defaults). Tests: an app profile overrides a pack default with the same id; a
   project override beats both; `fdm.exceeds_build_volume` follows the resolved profile.

## Constraints
- No new dependencies. Core never imports packs; packs never import each other.
- Sandbox defaults never get weaker: every existing sandbox test stays green unchanged.
- Docker tests marked `docker`; `just check` stays as it is (decision on TASK-0004 Q8).
- mypy strict, warnings as errors.

## Acceptance criteria
- [ ] `just check` passes; CI Docker jobs pass, including the smoke test.
- [ ] Scratch tests in 1.4 pass.
- [ ] Firmware jobs no longer write anything but outputs to `/out`; R2 and R3 source
      archive hashes match TASK-0006's.
- [ ] Smoke test passes, and the report shows it failing for each check when its
      assumption is broken on purpose (for example a wrong pinned version, `TMPDIR` on
      `noexec`, a removed symlink).
- [ ] Settings tests in 4.5 pass; `just cad-r1 [profile]` still works.

## Report: extra sections required
1. Scratch peak use and chosen sizes; firmware job timings before and after.
2. The exact PlatformIO lock file names, download wording and paths the smoke test pins.
3. Friction log (sandbox, settings).

## Out of scope
Firmware and CAD image slimming, flash set and Web Serial, per-user settings and
authentication, persistence of the project settings layer, API, front end.
