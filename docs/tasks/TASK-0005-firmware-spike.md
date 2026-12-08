# TASK-0005: Firmware pipeline spike (PlatformIO in the sandbox, electronics and firmware packs)
Phase: 0 (spike C, kept as production code where marked)   Depends on: TASK-0004   Size: L

## Objective
Prove the path from model to compiled, tested firmware: read the electrical design (MCU
pins, connections, nets) from the project model, generate a PlatformIO project from
templates, compile it and run host-side unit tests inside the existing sandbox with no
network, and record the binary and source as artefacts. Use R3 (two servos) and R2 (I2C
sensor on a bus net) so the generator is driven by the model, not written for one product.

## Context
- Read: `docs/architecture.md`, `docs/project-model.md`, `docs/pack-interface.md`
  (generators), ADR-0005, ADR-0006, ADR-0007, `docs/safety-policy.md`, TASK-0004 report.
- Reuse `core/jobs`, `core/storage`, `run_generator` and the per-artefact inputs from the
  TASK-0004 follow-ups. Inspect them before changing anything.
- Templates only. No AI-written code yet, but the job is treated as untrusted.

## Requirements

### 1. Firmware image (`infra/images/firmware/`)
1. Python 3.12 slim + PlatformIO Core, with the `espressif32` platform, its toolchain, the
   Arduino framework and the `native` platform (host tests, Unity) **pre-installed at
   image build time**, so jobs run with `--network none`. Pin all versions; report them.
2. Pre-install a small allowlist of libraries the templates use (servo control for ESP32,
   one common I2C temperature/humidity sensor library). Report the list. Jobs cannot add
   libraries; a template needing an unlisted library is a generator error finding.
3. Build a dummy project during the image build so the first real job is warm. Report
   image size and cold/warm compile times. `just firmware-image` builds it.

### 2. `packs/electronics`
1. Move the electrical kinds, port types, connection types and net types out of the test
   fixture pack (as TASK-0004 did for mechanical).
2. Board definitions as data (JSON): one generic ESP32 dev board. Each GPIO port lists
   capabilities as properties (`gpio` number, `digital_out`, `pwm`, `adc`, `input_only`,
   `strapping`). Driven by data, not code, so other boards are a new file.
3. Validators: a PWM or digital output signal on an `input_only` pin is an error; using a
   `strapping` pin gives a warning; I2C bus nets must have SDA and SCL members on
   capable pins.

### 3. `packs/firmware`
1. Component kind `firmware.module` (exists in fixtures; move it) and a generator that
   reads the MCU, its connections and nets, and the requirements with subjects, and
   produces a PlatformIO project:
   - `platformio.ini` with an `esp32` env and a `native` test env.
   - `include/pins.h` generated from the model (no hand-written pin numbers anywhere).
   - `include/limits.h` generated from requirements (e.g. pan range from R3's range
     target) so the clamping logic follows the model.
   - `src/main.cpp` from templates per peripheral role: servo output, I2C sensor read.
     A simple line-based serial command protocol (e.g. `pan 90`, `read`) is enough.
   - `lib/` logic split so the parser and clamping are testable on the host, plus
     `test/` Unity tests run with `pio test -e native`.
2. The job compiles the `esp32` env and runs the native tests; output: `firmware.bin`,
   a source archive (`.tar.gz`, deterministic: sorted entries, fixed mtimes), build log,
   test results JSON. Each artefact declares its own inputs (per-artefact inputs).
3. Compile errors or failing tests are findings (`firmware.build_failed`,
   `firmware.tests_failed`) with the relevant log excerpt, never exceptions.
4. `firmware` must not import `electronics`; pin data arrives through port properties.

### 4. Developer commands
`just fw-r3` and `just fw-r2`: build the model, generate, compile, test; print findings,
artefact paths, binary size. If Malcolm has an ESP32 board, document a manual flash with
`esptool` in the report (optional, not an acceptance item).

## Constraints
- No new back-end runtime dependencies. PlatformIO lives only in the firmware image.
- Docker tests marked `docker`; extend the CI Docker job to build the firmware image
  (cached) and run them.
- Import boundaries as before; extend the "kept out of the back end" check to platformio.
- mypy strict, warnings as errors.

## Acceptance criteria
- [ ] `just check` passes; CI Docker job passes.
- [ ] `just fw-r3` and `just fw-r2` compile and pass host tests with no network.
- [ ] Moving R3's pan servo signal to another GPIO through a change set changes `pins.h`,
      marks the firmware artefacts stale, and regenerating gives a new hash.
- [ ] Changing R3's pan range requirement changes `limits.h` and a host test proves the
      new clamp.
- [ ] Servo signal on an input-only pin: error finding before any job runs.
- [ ] A template that fails to compile (test-only fault injection) gives
      `firmware.build_failed` with a log excerpt.
- [ ] Generating twice from the same version gives identical source archive hashes.

## Report: extra sections required
1. Versions, image size, timings.
2. Friction log (model, pack interface, generator interface, sandbox).
3. What a second board (e.g. an RP2040 or an AVR board) would need: data only, or code?
4. What Web Serial flashing (next phase) will need from the artefacts.

## Out of scope
AI-written firmware, Web Serial flashing, Wi-Fi/web control, the companion web app,
per-project Git repositories, OTA, non-Arduino frameworks.
