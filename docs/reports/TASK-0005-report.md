# TASK-0005 report: Firmware pipeline spike (PlatformIO in the sandbox, electronics and firmware packs)

Branch: task/0005-firmware-spike    Commits: 53f56d8 e190a5e 5020e31 5c4b17b 4dcd94f; thinker follow-ups 5a9b55b 9be262f (+ this update)    Date: 2026-12-08

## Summary
The model now drives compiled, host-tested ESP32 firmware for R3 (two servos) and R2 (an I2C sensor on a bus net):
- A new `electronics` pack holds the electrical kinds, types and rules (moved out of the fixture pack), a JSON board file for a generic ESP32 dev board, and pin checks.
- A new `firmware` pack reads the MCU, what is wired to its GPIO ports and the range requirements on those parts. It generates a PlatformIO project from templates (`pins.h`, `limits.h`, `main.cpp`, a host-testable parser and clamp library, Unity tests), then compiles and tests it in a new firmware sandbox image with `--network none`.
- The outputs are four artefacts: `firmware.bin`, a deterministic `source.tar.gz`, `build.log` and `tests.json`. Each declares its own inputs.

`just check` passes (344 tests) and all 22 Docker tests pass locally (16 existing, 6 new firmware tests). `just fw-r3` and `just fw-r2` compile and pass their host tests offline. All acceptance criteria are met except one I could not verify: the CI Docker job has not run, because I have not pushed the branch.

## Files changed
- **`packs/electronics/`** (new):
  - `kinds.py`: kinds, port, connection and net types, and rules. Moved from the fixture pack, plus:
    - the new `electrical.gpio` and `electrical.digital_input` port types;
    - the GPIO output rule;
    - the I2C SDA/SCL check.
  - `boards.py`: `Board`, `load_boards`, `gpio_ports` and `mcu_board`.
  - `boards/esp32_devkit.json`: the generic ESP32 dev board.
  - `pins.py`: the `electronics.pins` validator (strapping pins; ports that disagree with their board).
  - `__init__.py`: `register(registrar, boards=None)`.
- **`packs/firmware/`** (new):
  - `inputs.py`: the read step.
  - `templates.py`: peripheral templates, the library allowlist, and the installed platforms.
  - `sources.py`: project files and the deterministic archive.
  - `generator.py`: the job and artefacts steps, `make_generator` and `GENERATOR`.
  - `job/firmware_job.py`: the sandbox job. It uses only the standard library, so it is linted and type-checked but never imported.
  - `templates/`: `platformio.ini.tmpl`, `main.cpp.tmpl`, `test_main.cpp.tmpl`, `control.h` and `control.cpp`.
  - `__init__.py`: registers the `firmware.module` kind and the `firmware.platformio` generator.
- **`core/packs/generators.py`, `core/packs/generate.py`**: `artefacts` may return findings instead of drafts (Decision 1).
- **`infra/images/firmware/`** (new): `Dockerfile`, `libraries.txt`, `pio-home.sh` (the entrypoint) and the `warm/` project.
- **`backend/scripts/fw.py`**: the script behind `just fw-r3` and `just fw-r2`.
- **`justfile`**: adds `firmware-image`, `fw-r3` and `fw-r2`; `test-docker` now needs both images.
- **`.github/workflows/ci.yml`**: the sandbox job also builds the firmware image, with the GitHub Actions layer cache, and first frees runner disk space.
- **`backend/pyproject.toml`**: a fourth import-linter contract that forbids `platformio`; the docker marker text.
- **Tests**:
  - `fixtures/fixture_pack.py`: electrical items and `firmware_module` removed; `register_all` adds electronics and firmware. The servo gets a `rest_angle` parameter, and the port-pair whitelist gets the two GPIO pairs.
  - `fixtures/r3_pan_tilt.py`:
    - the MCU is built from the board file;
    - servo signals have `protocol="servo"`;
    - the pan and tilt ranges are now RangeTargets whose subject is the servo's `rest_angle` (Decision 4).
  - `fixtures/r2_data_logger.py`:
    - the MCU is built from the board file;
    - the I2C bus uses GPIO 21 and 22, with `sda` and `scl` parameters;
    - the sensor has `device="sht31"`.
  - New fixtures: `wiring.py`, `firmware.py` and `fake_firmware.py`.
  - New tests: `test_electronics.py` (15), `test_firmware.py` (22), `test_firmware_docker.py` (6, Docker), and one test in `test_generators.py`.
  - Updated for renamed kinds and codes: `test_model_changes.py` and `test_reference_products.py` (the R2 I2C net now has 5 members).
- **Docs**:
  - `pack-interface.md` (v0.4): artefacts may return findings; new artefact values; a table of port property conventions between packs; the new packs.
  - `glossary.md`: "Board file" and "Firmware module".
  - The task file is committed.

## Decisions made
1. **The generator's `artefacts` step may return findings** (`list[ArtefactDraft] | list[Finding]`), as `read` already could. The job exits 0 when a compile or a test fails and reports the outcome in `result.json`. The pack then turns it into `firmware.build_failed` or `firmware.tests_failed`, never an exception. Without this, a failure could only be the generic `generator.job_failed`. This changes the pack interface, not core entity types. **Accepted as ADR-0008.**
2. **A GPIO port has no direction.** Its use comes from what it is wired to:
   - wired to a `pwm_input`, it drives PWM;
   - wired to a `digital_input`, it drives a digital output;
   - named as `sda` or `scl` of an I2C net, it is a bus line.

   The checks are a compatibility rule on (`gpio`, `pwm_input` | `digital_input`): `input_only` gives `electronics.output_on_input_only_pin`, and a missing capability gives `electronics.pin_lacks_capability`. Strapping pins in use give an `electronics.strapping_pin` warning, from a model validator.
3. **I2C SDA and SCL** are net parameters (`sda` and `scl` hold member GPIO port IDs). A port can be in only one net, and its role on the bus is not a property of the pin. The `electrical.i2c_bus` validator checks that both are member GPIO ports that can drive outputs, that they are different pins, and that the bus has no other GPIO members. It also keeps the address check. `electrical.i2c_controller` is gone: R2 used it only as the MCU's bus port.
4. **Servo ranges come from requirements.** R3's `req_pan_range` and `req_tilt_range` are now `RangeTarget`s of 0 to 180° and 0 to 90°. Their subject is the servo's new `rest_angle` parameter (90° and 45°), so they are still evaluated, and met.
   - The firmware clamps to the tightest angle range whose subject is the servo.
   - With no such requirement, it clamps to full travel, 0 to 180°.
   - Using `rest_angle` as the subject is a stretch (friction 2).
5. **Peripheral roles come from port properties.** A servo is a `pwm_input` with `protocol="servo"`. An I2C device is an `i2c_target` with a `device` property (for example `sht31`). Templates are keyed `servo` and `i2c:<device>`. Peripherals with no template are listed as `unsupported` and left out: R2's RTC and display have no `device`, and its SD card is on SPI. They do not block generation.
6. **Command names come from component names**, without the word "servo": "Pan servo" gives `pan`. They must be unique and valid identifiers, and servo commands are at most 15 characters (`firmware.name_conflict`, `firmware.bad_name`).
7. **The source archive is made by the pack**, not by the job:
   - it is a pure function of the read inputs, with sorted entries, mtime 0, owner 0:0, fixed modes and a gzip header with no name and mtime 0;
   - it is sent to the job as `/in/source.tar.gz`; the job builds exactly that and returns a copy;
   - `artefacts` checks that the copy is byte-identical (`firmware.source_mismatch`), so an untrusted job cannot swap the sources.
8. **Per-artefact inputs.** `firmware.bin`, `source.tar.gz` and `build.log` are made from everything read. `tests.json` is made only from the module, the servos and their requirements: the host tests use names and limits, never `pins.h`. So **moving a pin leaves `tests.json` fresh**, and the other three become stale. This is the truthful provenance, but it reads "marks the firmware artefacts stale" as "the artefacts the pin went into" (see Deviations).
9. **The read step reports no-go conditions before any job runs.** The firmware pack cannot import electronics, so it re-checks the pin it reads (`input_only` or no `pwm` gives `firmware.pin_not_output`). The same goes for:
   - a platform that is not installed (`firmware.platform_not_installed`);
   - a template that is not written for the platform (`firmware.no_template`);
   - a template library outside the allowlist (`firmware.library_not_allowed`);
   - an empty servo range;
   - a missing MCU.
10. **`include/limits.h` shadows the C library header** of the same name for the whole project, because PlatformIO adds `include/` with `-I`. It therefore starts with `#include_next <limits.h>`. This works with both the xtensa GCC and host GCC builds. Renaming the file would be simpler (friction 6).
11. **Kind names.**
    - Component kinds take the pack prefix: `electronics.mcu_board`, `electronics.power_supply`, `electronics.regulator` and `firmware.module`.
    - Port, connection and net types keep their `electrical.` domain prefix, so the many port IDs and tests stay unchanged.
    - Rule codes changed from `fixture.*` to `electronics.*`.
    - `purchased_part.sensor`, `rtc` and `sd_card` stay in the fixture pack with the servo, display and button: they are catalog-like parts, not electrical types.
12. **Boards are configurable** like printer profiles: `electronics.register(registrar, boards=...)`. The pack itself only checks a board's `id` against its file name. `mcu_board(...)` builds the component, with one `electrical.gpio` port per pin and the board's `firmware_*` parameters.
13. **Sandbox fixes found by running for real:**
    - **PlatformIO writes lock files** beside `platforms/` and `packages/`. The image's entrypoint (`pio-home`) therefore creates a writable PlatformIO home in `/tmp`, with symlinks into the read-only `/opt/platformio`.
    - **`pio test` installs Unity into each project's `.pio/libdeps/<env>`.** It ignores global libraries (`package/commands/install.py`). The image keeps the warm-up project's libdeps in `/opt/vibecreate/libdeps`, and the job copies them into the project. Generated projects use the same env names (`esp32`, `native`).
    - **esptool is a PyInstaller binary that unpacks into `$TMPDIR`**, and `/tmp` is `noexec`. The job therefore sets `TMPDIR` to a scratch folder under `/out/.work`, which it deletes before exiting.
    - The build happens under `/out/.work`, because `/tmp` is 64 MB and `noexec` and the host tests are executables.

    None of these needed a core change.
14. **The platform is pinned in `platformio.ini`** (`espressif32@9.0.0`, `native@1.2.1`) to what the image has, and there are no `lib_deps`. Libraries come only from the image, so a project cannot add one. `INSTALLED_PLATFORMS`, `NATIVE_PLATFORM` and `ALLOWED_LIBRARIES` in `templates.py` must be kept in step with the Dockerfile and `libraries.txt`. Comments in both point at each other.

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` | pass, exit 0: Ruff clean, mypy strict (84 files), import contracts 4 kept / 0 broken, pytest 344 passed and 22 deselected (warnings as errors), Vitest 3 passed |
| `just test-docker` | pass: 22 passed in 2 min 12 s (11 sandbox, 5 CAD, 6 firmware) |
| `just fw-r3` | Findings: none; binary 305,424 B; 8 host tests passed (output below) |
| `just fw-r2` | Findings: none; binary 317,232 B; 6 host tests passed |
| `just firmware-image` | builds; see timings |
| `lint-imports` with a probe `import platformio` in a pack | the new contract is BROKEN, as intended |
| probe `from vibecreate.packs import electronics` in `packs/firmware` | "Packs are independent" is BROKEN, as intended |
| `grep -rn "type: ignore" backend/` | no hits |
| `git diff main -- backend/uv.lock` | unchanged: no new back-end dependencies |

```
$ just fw-r3
Generate, compile and test took 14.4 s
Findings: none
firmware.bin   /home/flosh/code/vibecreate/var/artefacts/a2c9f731...74ee93.bin
               binary size 305424 B
source.tar.gz  /home/flosh/code/vibecreate/var/artefacts/5c408546...61d5.gz
build.log      /home/flosh/code/vibecreate/var/artefacts/c3120f69...cce3.log
tests.json     /home/flosh/code/vibecreate/var/artefacts/5372d964...ed12.json
               host tests passed: 8
```

## Acceptance criteria
- [ ] `just check` passes (above); **the CI Docker job is not yet verified.** It is written (`.github/workflows/ci.yml`, job `cad`, now "Sandbox images (CAD, firmware)") and mirrors `just firmware-image` plus `just test-docker`, which pass locally. I did not push. Risk: the image is 7.4 GB unpacked, so the job first frees disk space, and the first uncached build will take about 10 minutes.
- [x] `just fw-r3` and `just fw-r2` compile and pass their host tests with no network (above). Every job runs with `--network none`. PlatformIO does not try the network at all, because the platforms, libraries and Unity are already in place: R3 takes 13 to 15 s.
- [x] Moving R3's pan servo signal to another GPIO through a change set (GPIO 18 to 25, an UpdateNode on the wire's `port_a`):
  - changes `pins.h` (`#define PIN_PAN 25`);
  - marks every firmware artefact made from the pin stale: `firmware.bin`, `source.tar.gz` and `build.log`. `tests.json` correctly stays fresh, because the host tests are not made from the pins (Decision 8, confirmed by the thinker; `test_firmware.py::test_moving_a_pin_leaves_the_test_results_fresh`);
  - regenerating gives new hashes for the binary and the sources, and nothing is left stale.

  Tests: `test_firmware.py::test_moving_the_pan_signal_changes_pins_h_and_the_artefacts` (fake job) and `test_firmware_docker.py::test_moving_the_pan_signal_gives_a_new_binary` (real build).
- [x] Changing R3's pan range requirement (to 30 to 150°) changes `limits.h` (`LIMIT_PAN_MIN_DEG 30`, `LIMIT_PAN_MAX_DEG 150`) and the generated test. The test parses `pan 180` and expects the clamp to give `150`, and `30` for `0`. That case, `test_pan_is_clamped_to_30_150`, **PASSED on the host**: `test_firmware_docker.py::test_a_narrower_pan_range_is_proven_by_a_host_test`, and `test_firmware.py::test_changing_the_pan_range_changes_limits_h_and_the_test`.
- [x] A servo signal on an input-only pin is an error finding before any job runs:
  - `test_electronics.py::test_a_servo_signal_on_an_input_only_pin_is_rejected`: the change set moving it to GPIO 34 is rejected with `electronics.output_on_input_only_pin`;
  - `test_firmware.py::test_an_input_only_servo_pin_fails_before_any_job`: the same change applied without validation gives the generator's `firmware.pin_not_output`, and the job runner received no spec.
- [x] A template that does not compile gives `firmware.build_failed` with a log excerpt. `test_firmware_docker.py::test_a_template_that_does_not_compile_is_a_build_failure` injects a broken servo template through `make_generator`. The message, from a real run:
  ```
  cmp_firmware did not compile:
  src/main.cpp:15:1: error: expected unqualified-id before 'this'
  src/main.cpp:18:1: error: expected unqualified-id before 'this'
  *** [.pio/build/esp32/src/main.cpp.o] Error 1
  ...
  ```
  Also `test_firmware.py::test_job_results_that_failed_are_findings`, for build failed, tests failed and a tampered archive.
- [x] Generating twice from the same version gives identical source archive hashes:
  - `test_firmware_docker.py::test_generating_twice_gives_identical_source_archives` (real job);
  - `test_firmware.py::test_generating_twice_gives_the_same_source_archive`;
  - `test_the_source_archive_is_deterministic` (sorted entries, mtime, owner, gzip header).

## Report: extra sections

### 1. Versions, image size, timings
**Versions** (all pinned in `infra/images/firmware`):
- base `python:3.12-slim`, plus `gcc`, `g++` and `libc6-dev` for the native tests;
- **PlatformIO Core 6.2.0**;
- **platformio/espressif32 9.0.0**, which brings framework-arduinoespressif32 4.40000.0 (Arduino-ESP32 4.0.0), its esp32-libs 4.0.0, toolchain-xtensa-esp-elf and toolchain-riscv32-esp 15.2.0+20251204, esptool, the two gdb packages and tool-scons;
- **platformio/native 1.2.1**.

These were the latest releases on 2026-12-08.

**Library allowlist** (`libraries.txt`, installed globally):
- **madhephaestus/ESP32Servo 3.2.1** (servo control; 6.0.0 exists, but 3.2.1 compiled cleanly against Arduino-ESP32 4.0.0 and I did not try 6.x);
- **adafruit/Adafruit SHT31 Library 2.2.2** (temperature and humidity, address 0x44, which is R2's sensor);
- **adafruit/Adafruit BusIO 1.17.4** (a dependency of the SHT31 library);
- **throwtheswitch/Unity 2.6.1** (the test framework; also pre-resolved per env, see Decision 13).

**Image size:** **7.38 GB unpacked, 1.73 GB compressed** (content size).
- Toolchains are 4.92 GB of it: xtensa 1.3 GB and riscv32 3.1 GB.
- The first version was 12.7 GB, before PlatformIO's 1.4 GB download cache was removed inside each layer.
- I tried removing the riscv32 toolchain and the gdb packages. The esp32 build then tries to download them, so they are required by the platform and cannot go.

**Timings** (WSL2, 4 CPUs, 5.8 GB):

| What | Time |
| --- | --- |
| Image build, all PlatformIO layers rebuilt (base, apt and pip cached) | 12 min 23 s (platform and toolchain download 4 min 56 s; most of the rest is exporting and unpacking the 7 GB image) |
| Image build, only the warm-up layer changed | 3 min 11 s |
| Warm-up compile of the dummy project during the build | 35 to 41 s (first ESP32 build: the framework, then the app) |
| `just fw-r3`, the first successful job on the fresh image | 14.4 s |
| `just fw-r3`, warm | 13.0, 13.5, 13.6 s |
| `just fw-r2`, warm | 15.1, 15.2, 19.2 s |
| Of which, `pio run -e esp32` (R2) | 15.2 s |
| Of which, `pio test -e native` | about 1 s |

**Cold versus warm:**
- The truly cold compile is the warm-up during the image build (about 40 s, in the build log).
- Jobs never share a build folder, so each job compiles the Arduino framework again. That is why the first job and later jobs take about the same 13 to 15 s.
- Before the TMPDIR fix the image had already been run once (a failed job), so "first job" is not quite first. I could not drop the page cache without root.
- A shared, read-only build cache could cut the time further (open question 5).

### 2. Friction log
1. **The generator interface could not report a failed but completed job** in the pack's own terms. Fixed by letting `artefacts` return findings (Decision 1).
2. **A requirement's subject must be a single value**, but a servo range is about *commanded angles*, which no parameter holds.
   - I used the servo's `rest_angle` as the subject so the requirement is evaluated; any value inside the range "meets" it.
   - The firmware finds the requirement through `subject.node_id` and ignores the parameter.
   - What is missing is a requirement "about a component" without a value, or about a port's signal range.
3. **GPIO direction is implicit.** It comes from what the pin is wired to (Decision 2). This works for PWM and digital outputs. Inputs, an ADC sensor or a button, need a `*_output` port type on the peripheral and its own rule. An MCU pin that is both input and output (I2C) needed net parameters.
4. **SDA and SCL as net parameters holding port IDs** are references the model does not know about. Renaming or removing a port does not update them, and `diff` shows them as plain strings. A typed "member role" on net membership (`members: {port_id: role}`) would be cleaner. That is a core entity change, so I did not make it.
5. **Cross-pack conventions keep growing.** Port property names (`gpio`, `input_only`, `protocol`, `device`), MCU parameters (`firmware_*`) and the net type name `electrical.i2c_bus` are now shared vocabulary between electronics and firmware. They are documented in `pack-interface.md`, but nothing checks them. A typo means "no servos found", not an error.
6. **`include/limits.h` collides with the C library header**; `#include_next` handles it (Decision 10). The task named the file, so I kept it; `fw_limits.h` would avoid the trick.
7. **PlatformIO is not built for a read-only home** (lock files, `.cache`, per-project test framework installs) or for a `noexec` `/tmp` (esptool). Each needed a workaround in the image or the job (Decision 13). They are all in our files, but they rely on PlatformIO internals, which a PlatformIO upgrade could change.
8. **Port IDs are a convention of the board helper** (`<prefix>_gpio_<n>`). A change set that moves a wire must name the port by ID, so the AI will need the board's port list in its context.
9. **There is no "changed ports" for a connection update.** Moving the wire marks the whole connection changed, which is fine here: the connection is in the read set.
10. **Fixture whitelist** (TASK-0003 friction 9) now needs the GPIO pairs as well. It spans three packs.
11. **Sandbox job limits** are per spec, but `/tmp` (64 MB, `noexec`) is fixed in core. The firmware job works around it by using `/out`. A per-spec scratch size or exec flag would be cleaner (open question 6).

### 3. What a second board needs: data only, or code?
- **Another ESP32 board** (for example an ESP32-S3 or C3 dev board, or another ESP32-WROOM layout) needs **data only**. That is a new JSON file in `packs/electronics/boards/` with its GPIOs, capabilities and `firmware: {platform: espressif32, board: <pio board id>, framework: arduino}`. The espressif32 platform in the image already covers those chips, and ESP32Servo supports them. `test_electronics.py::test_a_second_board_is_a_new_file` shows the model side. The C3 and C6 boards use the riscv32 toolchain that is already installed; the image does not change.
- **An RP2040 or AVR board** needs **data, image changes and some template code**:
  - **data**: the board JSON (for example `platform: atmelavr`, `board: uno`, logic level 5 V);
  - **image**: install the platform (`atmelavr` or `raspberrypi`) and its toolchain, and add its servo library (Arduino `Servo`) to the allowlist. That adds image size;
  - **firmware pack**: add the platform to `INSTALLED_PLATFORMS`, and give the servo template a variant for that platform, because `ESP32Servo` and `setPeriodHertz` are ESP32-only. Templates already declare `platforms`, so this is a new template entry, not new generator code. Without it you get `firmware.platform_not_installed` and `firmware.no_template`;
  - `Wire.begin(SDA, SCL)` with pin arguments is ESP32-specific; AVR uses fixed I2C pins, so the I2C setup needs a platform variant too. That is a small code change: setup is not yet a per-template snippet.

  Nothing in the generator's read step, the archive, the job or core changes.

### 4. What Web Serial flashing will need from the artefacts
- **Only `firmware.bin` (the app image at 0x10000) is recorded today. That is not enough to flash a blank board.** Flashing from the browser (esptool-js) needs the full set with offsets:
  - `bootloader.bin` at 0x1000;
  - `partitions.bin` at 0x8000;
  - `boot_app0.bin` at 0xe000;
  - the app at 0x10000.

  Alternatively, one merged image at 0x0. All of these exist in `.pio/build/esp32/` after the build. The job should return them, or run `esptool merge_bin` in the sandbox, and record a flash manifest artefact (chip, flash mode, frequency and size, files and offsets) in the format esp-web-tools reads.
- **The binary's provenance** (`generated_from` with `input_version`) is what the UI needs to warn "this binary is stale" before flashing.
- **The serial protocol** (115200 baud, line commands, `ready` on boot) is in the `main.cpp` header comment. A machine-readable protocol description (commands, value ranges from `limits.h`) should become an artefact value or file, so the browser console and the companion app can offer the right commands.
- **The binary is not reproducible**: two builds of the same sources differ (`firmware.bin` hashes in the determinism test are not compared). Flashing should therefore key on the artefact's `sha256` as stored, not on rebuilding.
- I did not do a manual `esptool` flash. No ESP32 board was confirmed available, and it is optional. With a board connected, the command for the stored app image on a board that already has a bootloader is: `esptool.py --chip esp32 --port /dev/ttyUSB0 --baud 460800 write_flash 0x10000 <var/artefacts/...bin>`. A blank board needs the other three files above.

## Thinker follow-ups
Decisions on this report, applied on the same branch, one commit each, with `just check` passing after each:

1. **ADR-0008 accepted** (5a9b55b): a generator's `artefacts` step may return findings. `docs/decisions/ADR-0008-generator-findings.md` sets out the context, decision and consequences. `docs/pack-interface.md` now lists ADR-0008 and documents the convention for job outcome versus job failure: exit 0 when the job ran to completion, and report the outcome in the job's own output.
2. **`tests.json` stays fresh when a pin moves** (9be262f). This is the correct provenance. New test: `test_firmware.py::test_moving_a_pin_leaves_the_test_results_fresh`. It asserts that the test results are made from exactly the module, the two servos and the two range requirements, never the MCU or the wire, and that after a pin move they are fresh while the binary is stale. The acceptance note above is reworded.
3. **`rest_angle` stays as the subject of R3's range requirements**, as a spike workaround (Decision 4, friction 2). Later work arising from this report:
   - **A model concept for commanded or runtime values**, as opposed to rest or static parameters. A requirement such as "the pan servo is commanded between 0 and 180 degrees" should have a subject that means the commanded value, so it neither borrows `rest_angle` nor is "met" by any one value inside the range.
   - **Pin the PlatformIO internals the sandbox relies on**, with a smoke test that fails loudly when PlatformIO is upgraded:
     - the writable home with symlinked `packages`, `platforms` and `lib` (lock files beside them);
     - the copy of Unity into `.pio/libdeps/<env>`, because `pio test` ignores global libraries;
     - esptool's PyInstaller scratch in `$TMPDIR`.

     The test should run inside the image with the job's sandbox flags. It should check each assumption directly (lock-file paths, the test framework spec in `EXTRA_LIB_DEPS`, no network access during `pio run` and `pio test`), not only that a full build happens to pass.
   - **Firmware image size** (7.4 GB unpacked, 4.9 GB of it toolchains): look at a shared read-only build cache, a slimmer base, or dropping platform packages the ESP32 build does not use, if the platform can be told it does not need them.
   - **Bootloader and partition artefacts for browser flashing**: return `bootloader.bin`, `partitions.bin` and `boot_app0.bin` (or a merged image), plus a flash manifest with chip, flash settings and offsets, as set out in section 4.

## Deviations from the task
- **`tests.json` stays fresh when a pin moves** (Decision 8). The thinker confirmed this is the correct provenance: the host tests do not use `pins.h`. So "marks the firmware artefacts stale" holds for the artefacts made from the pin, which are the binary, the sources and the build log.
- **A pack interface change in core** (Decision 1): `artefacts` may return findings. It is not an entity type change, and it is needed so build and test failures can be findings and not exceptions.
- **R3's range requirements changed form**, from "at least 180°" to explicit 0 to 180° and 0 to 90° ranges with a subject (Decision 4), so the clamp can follow the model.
- **`electrical.i2c_controller` was removed** (Decision 3).
- **Cold compile timings** are from the image build's warm-up, not a separate cold job (section 1).
- **The CI Docker job is unverified** until the branch is pushed.

## Tool and dependency versions
- Back end: **no new dependencies** (`uv.lock` unchanged). PlatformIO exists only in the firmware image, and an import-linter contract forbids importing it.
- Firmware image: PlatformIO Core 6.2.0, espressif32 9.0.0 (Arduino-ESP32 4.0.0, GCC 15.2.0 toolchains), native 1.2.1, ESP32Servo 3.2.1, Adafruit SHT31 Library 2.2.2, Adafruit BusIO 1.17.4 and Unity 2.6.1, on `python:3.12-slim`.
- CI actions unchanged (`docker/setup-buildx-action@v4`, `docker/build-push-action@v7`).
- Local: Docker Engine 29.10.1, uv 0.13.13.

## Open issues and questions for the thinker
1. Accept "`artefacts` may return findings" as part of the generator interface (ADR, together with TASK-0004's `artefacts(inputs, result)`)? **Answered:** accepted as ADR-0008 (Thinker follow-up 1).
2. Should `tests.json` go stale on pin moves (all inputs), or keep the narrower provenance (Decision 8)? **Answered:** keep it fresh (Thinker follow-up 2).
3. Net member roles (SDA and SCL) are net parameters holding port IDs (friction 4). Should the model get typed member roles (a core entity change, so an ADR)?
4. How should a requirement on a range of commanded values be expressed (friction 2): a subject without a parameter, or a port property such as `signal_range` on the servo's PWM input?
5. The image is 7.4 GB, almost all of it toolchains. Is that acceptable for deployment? Should jobs share a read-only build cache of the compiled framework, which would take about 13 s down to a few seconds, at the cost of sandbox complexity?
6. Should `JobSpec` allow a scratch tmpfs size and exec flag (friction 11), in place of building under `/out`?
7. The next phase needs the full flash set (bootloader, partitions, boot_app0, or a merged image) plus a flash manifest (section 4). Should it go in the firmware job now, or with Web Serial?
8. Rename `include/limits.h` to avoid the `#include_next` trick (friction 6)?
