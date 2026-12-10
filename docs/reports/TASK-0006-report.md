# TASK-0006 report: Project model v0.3 (net roles, range values, edge updates, process specs)

Branch: task/0006-model-v0-3    Commits: 489a2c8 903fb07 9e8e503 6126d07 9e108f9 3ba8137 56aabfd; thinker follow-ups f370cf5 6c2bfe2 be4b5bc (+ this update)    Date: 2026-12-10

## Summary
Model v0.3 is implemented as specified in ADR-0009 and ADR-0011 and the task's sections 3 and 4.
- Net members carry typed roles, which core checks.
- Parameters can hold a `QuantityRange`, and requirements are evaluated against range subjects.
- Process kinds have parameter specs.
- A new `UpdateEdge` operation refreshes `generated_from` provenance, and a `linked()` helper replaces ad-hoc edge loops.

The electronics and firmware packs and the R2/R3 fixtures are migrated. The I2C bus uses `sda`/`scl`/`target` roles, and R3's servos carry a `command_range` that the firmware clamps to. `limits.h` is now `vc_limits.h`.

`just check` passes (396 tests). Docker was not available in the environment I worked in, so the Docker tests (`pytest -m docker`, which compile and host-test R2 and R3 like `just fw-r2`/`just fw-r3`) are left to the CI "Sandbox images" job.

ADR-0010 is not implemented: there is no `Placement` and no `placed_in`.

## Files changed
- **Core**
  - `core/model/nodes.py`: `NetMember(port_id, role)`. `Net.members` is a tuple of them, and Net has `port_ids`, `ports_with_role` and `role_of`. Also `QuantityRange` (with `problem()` and `min..max` rendering), which `ParameterValue` now includes.
  - `core/packs/registry.py`:
    - `NetRoleSpec`, and `NetTypeSpec.roles` with the registration checks;
    - `net_type(..., roles=...)`;
    - the validator-side member class is renamed `NetPort` (with `role`), and `NetContext` gains `members_with_role` and `role_of`;
    - the `range` spec kind;
    - `ProcessKindSpec.parameters` and `process_kind(name, properties=..., description=...)`.
  - `core/model/project.py`:
    - role validation (`_check_net_roles`), run before the net validator, which is skipped on role errors;
    - `parameter.range_invalid` (`_check_ranges`) and range kind and dimension checks;
    - process parameter checks (`_check_process`);
    - range requirement evaluation (`_check_range_requirement`);
    - `linked()`.
  - `core/model/changes.py`:
    - `UpdateEdge` (apply, parse, describe) with `change.edge_identity_changed`;
    - diff of net members (`members[<port>].role`), and `describe` of member values.
  - `core/model/dependencies.py`: walks `Net.port_ids`.
  - `core/packs/generate.py`: `run_generator` emits `UpdateEdge` for a changed `generated_from` input and `RemoveEdge` only for inputs no longer read.
- **Packs**
  - `packs/electronics/kinds.py`:
    - `I2C_ROLES` on `electrical.i2c_bus`;
    - `i2c_bus` reads role members;
    - `electrical.pwm_input` gains an optional `command_range` (range of Angle).
  - `packs/electronics/pins.py`: uses `Net.port_ids`.
  - `packs/fdm/printability.py` and `__init__.py`:
    - `PRINT_PARAMETERS` (`printer_profile` is required; `layer_height` and `infill_percent` are optional);
    - the `fdm.profile_missing` warning is removed;
    - `produces` is followed with `linked()`.
  - `packs/firmware/inputs.py`:
    - servo limits come from the PWM input's `command_range`, with rest at the midpoint;
    - requirements are no longer read;
    - SDA/SCL come from member roles;
    - the MCU is found through `linked(..., "depends_on")`.
  - `packs/firmware/sources.py`, `templates.py`, `templates/*.tmpl`: `include/vc_limits.h`, with no `#include_next`.
- **Tests and fixtures**
  - New: `test_model_net_roles.py` (a non-electrical shared-shaft net type), `test_model_ranges.py`, `test_model_update_edge.py`.
  - Updated: `test_model_project.py` (process specs), `test_electronics.py`, `test_firmware.py`, `test_fdm.py`, `test_generators.py`, `test_model_changes.py`, `test_model_nodes.py`, `test_model_dependencies.py`.
  - `fixtures/builders.py` gains `members()`, and `net()` accepts `NetMember`.
  - `fixtures/r2_data_logger.py`: the bus is built with roles and has no net parameters.
  - `fixtures/r3_pan_tilt.py`: `command_range` replaces `rest_angle`, and the requirement subjects point at it.
  - `fixtures/fixture_pack.py`: `rest_angle` is removed from the servo kind.
  - `fixtures/firmware.py`: `set_pan_range` now changes the `command_range`, and the new `set_pan_requirement` changes only the requirement.
- **Docs**: `docs/project-model.md` (v0.3), `docs/pack-interface.md` (v0.5), `docs/glossary.md`.

## Decisions made
1. **The registry's net member class is renamed `NetPort`.** The registry already had a `NetMember` dataclass (port, component, spec), and ADR-0009 names the model's membership `NetMember(port_id, role)`. The validator-side class became `NetPort`, with a `role` field added. `members_with_role` returns `NetPort`s: the "(component, port, spec)" of ADR-0009 decision 4.
2. **A net with role errors skips its validator.** The validator can then rely on valid roles: `i2c_bus` reads `members_with_role("sda")` without re-checking counts.
3. **Role finding details.**
   - `net.role_missing` is one finding listing every member without a role.
   - `net.role_unknown` and `net.role_port_type` are one finding per member.
   - `net.role_count` is one finding per role, naming that role's member ports (none if the count is 0).
   - All carry only the net ID as node ID, plus port IDs.
4. **The I2C bus roles** are `sda` (GPIO, exactly 1), `scl` (GPIO, exactly 1) and `target` (`electrical.i2c_target`, any number).
   - Why exactly one: the model has one controller pin pair per bus, and the old validator already rejected extra GPIO members (`i2c_unexpected_pin`). `min_members=1` makes "SCL missing" an error, as the task asks.
   - Why a third role: ADR-0009 decision 3 says every member of a net type with roles needs one, so the devices need a role too. `target` matches the port type's name.
5. **Power rails get no roles.** `supply_current_budget` already tells supplies from loads by port type (`power_output` versus `power_input`). It neither guesses nor reads net parameters.
6. **`QuantityRange` is its own model; it does not reuse `RangeTarget`.** `RangeTarget` has a `kind: "range"` discriminator, which would put `"kind"` into the ADR's JSON shape. It also rejects bad bounds at parse time, which would turn the ADR's `parameter.range_invalid` finding into `schema.invalid`. `QuantityRange` therefore parses any two Quantities, and validation reports the problem. The dimension test is the existing isolated `same_dimension`/`check_dimension`, so an angle range is not a ratio range (tested).
7. **Invalid ranges are reported once.** An invalid range gives `parameter.range_invalid` only. The spec dimension check is skipped for it, and a requirement on it is `requirement.unevaluable` (info) rather than being evaluated.
8. **Process findings use the `process.` prefix** (`process.missing_value`, `process.value_type`, `process.value_dimension`, `process.unknown_value`). They come from the same `_check_values` path as components (`component.*`) and ports (`port.*`).
9. **`fdm.print` also declares `layer_height` (Length) and `infill_percent` (number) as optional.** The R1-R3 processes already use them, and leaving them out would add `process.unknown_value` warnings. `fdm.profile_missing` is removed, because the required spec now reports the same case as an error.
10. **`linked()` returns nodes sorted by ID**, de-duplicated, and skips edges to missing nodes. It lives in `core.model.project` next to `ProjectVersion`.
11. **Firmware rest position** is the midpoint of the commanded range (pan 90°, tilt 45°, the same as the old `rest_angle` values). As first submitted, the commanded range was intersected with the servo's 0 to 180° travel; after the thinker's answer to Q3, a range outside the travel is the error `firmware.range_outside_travel`. A single-angle range is `firmware.servo_range_empty`.
12. **The headers test's toolchain list** covers the C library, common POSIX/newlib headers, the Arduino core and the libraries in use, and Unity. It is a fixed list, as the task allows.

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` (after every commit) | pass; final: Ruff clean, mypy strict clean (87 files), import-linter 4 contracts kept, 399 passed / 22 deselected, Vitest 3 passed |
| `pytest -m docker`, `just fw-r2`, `just fw-r3` | not run: no Docker in this environment. CI's "Sandbox images" job runs `pytest -m docker` |
| pins.h comparison script (main at 7977083 vs this branch) | R2 and R3 `pins.h` byte-identical; also pinned by `test_pins_h_is_unchanged_by_net_roles_and_command_ranges` |
| `grep -rniE "sda\|scl\|servo\|i2c\|pwm\|firmware\|printer" src/vibecreate/core` | no product-specific names. Only a docstring in `core/jobs/runner.py` ("Core knows nothing about what a job does: CAD, firmware builds...") and the `electrical` domain literal and `voltage` dimension, which were there before |

## Acceptance criteria
- [x] `just check` passes. CI's result is reported in the PR.
- [x] R1, R2 and R3 build from empty with zero errors; JSON round trip and JSON Schema succeed (`test_reference_products.py`, `test_model_project.py::test_json_schema_generation`; `QuantityRange` and `NetMember` are in the schema: `test_model_ranges.py`, `test_model_net_roles.py`).
- [x] Role tests:
  - all five `net.role_*` codes fire on the shared-shaft fixture net type (`test_model_net_roles.py::test_role_*`);
  - both registration errors raise (`test_role_registration_errors`);
  - an R2 bus with no `scl` member gives `net.role_count` (`test_electronics.py::test_i2c_bus_needs_sda_and_scl`).
- [x] Range tests (`test_model_ranges.py`):
  - invalid range (`test_invalid_ranges_are_reported`);
  - dimension mismatch (`test_a_range_subject_of_another_dimension_cannot_be_compared`, `test_range_values_are_checked_against_the_spec`);
  - Range target met and unmet (`test_a_range_target_must_contain_the_subject_range`);
  - comparison against a range subject, where le uses max and ge uses min (`test_a_comparison_target_uses_the_max_or_the_min`).
- [x] Changing R3's pan `command_range` through a change set changes `vc_limits.h` and the generated test, and marks all four firmware artefacts stale (`test_firmware.py::test_changing_the_pan_range_changes_limits_h_and_the_test`). The host test proving the clamp is `test_firmware_docker.py::test_a_narrower_pan_range_is_proven_by_a_host_test`, which now goes through `command_range`. It runs in CI.
- [x] Changing only R3's pan requirement target to exclude the `command_range` gives a `requirement.unmet` warning, marks nothing stale and leaves the source archive hash and every project file unchanged (`test_changing_only_the_requirement_changes_no_generated_file`).
- [x] `UpdateEdge` tests (`test_model_update_edge.py`) cover a field change, a no-op, a rejected identity change and a rejected invalid `input_version` (both a missing one and a negative one). `run_generator` uses it (`test_generators.py::test_regenerating_after_a_change_updates_the_same_artefact`).
- [x] Process-kind spec test (3.2):
  - `test_fdm.py::test_a_print_process_without_a_profile_is_rejected_by_its_parameter_spec`;
  - core: `test_model_project.py::test_process_parameters_are_checked_like_component_parameters`.
- [x] `just fw-r2` and `just fw-r3` compile and pass host tests with no network: verified through the equivalent Docker tests in CI's Sandbox images job (green on 56aabfd); not run locally here (no Docker).

## Deviations from the task
1. **The "existing missing-input finding" does not exist in the firmware pack.** The task says a servo without `command_range` gives "the read step's existing missing-input finding". The firmware read step had no generic one (only `firmware.target_missing`, `firmware.i2c_address_missing` and similar). I added `firmware.input_missing` (error), modelled on `mechanical.enclosure_input_missing`.
2. **One `run_generator` test assertion changed.** The task asked for the regeneration and staleness tests to stay unchanged. They do, except one line in `test_regenerating_after_a_change_updates_the_same_artefact` that asserted the operations were `RemoveEdge` + `AddEdge`. It now asserts `UpdateEdge`, plus the `describe` line.
3. **Tests whose expectations moved from pack codes to core codes:**
   - `electronics.i2c_pins_missing` and `electronics.i2c_unexpected_pin` are gone; core role codes replace them. The I2C tests in `test_electronics.py` and two net tests in `test_model_changes.py` now expect `net.role_*`.
   - `fdm.profile_missing` became `process.missing_value`.

   No test was weakened: each case is still asserted, under its new code.
4. **Range rendering.** `describe` shows ranges as `20 deg..160 deg`, using the existing `Quantity.__str__` abbreviation, not the `20 degree..160 degree` written in ADR-0011's consequences.

## Report: extra sections

### 1. Counts (nodes, edges, connections, nets)
| Product | TASK-0005 (main 7977083) | TASK-0006 |
| --- | --- | --- |
| R1 | 42 / 26 / 16 / 0 | 42 / 26 / 16 / 0 |
| R2 | 32 / 29 / 4 / 4 | 32 / 29 / 4 / 4 |
| R3 | 43 / 51 / 13 / 0 | 43 / 51 / 13 / 0 |

The counts are unchanged: what moved is data inside nodes (net members, port properties), not nodes or edges.

### 2. Workarounds removed and their replacements
| Removed | Replaced by |
| --- | --- |
| `net_i2c` parameters `sda`, `scl` (port IDs as values) | Member roles `sda`, `scl`, `target` on `electrical.i2c_bus` (ADR-0009) |
| `electronics.i2c_pins_missing`, `electronics.i2c_unexpected_pin`, and the "SDA and SCL are one pin" check | `net.role_count`, `net.role_missing`, `net.role_port_type`; a port can only be one member (`net.duplicate_member`) |
| Firmware reading SDA/SCL from net parameters | `Net.ports_with_role("sda")` / `("scl")` |
| R3 servo `rest_angle` parameter (and its spec in the fixture pack) | `command_range` on each servo's `electrical.pwm_input` port. `rest_angle` had no other use: it was only a requirement subject and the firmware rest value |
| Pan and tilt requirement subjects `cmp_servo_*.rest_angle` | `cmp_servo_*.prt_servo_*_signal.command_range` |
| Firmware clamp limits from requirement targets (requirements read, and in `tests_read`) | `command_range` of the driven port; requirements are no longer read |
| `#include_next <limits.h>` in `include/limits.h` | The header is renamed `include/vc_limits.h` |
| `RemoveEdge` + `AddEdge` of a `generated_from` edge in `run_generator` | `UpdateEdge` |
| `fdm.profile_missing` warning | `printer_profile` required in the `fdm.print` spec (`process.missing_value`) |
| Ad-hoc edge loops | `linked()` in `firmware/inputs.py` (MCU via `depends_on`; the `_depends_on` helper is deleted) and `fdm/printability.py` (`produces`) |

Edge loops deliberately left as they are:
- `run_generator`'s scan of an artefact's existing edges, which needs the Edge objects and their `input_version`, not nodes;
- `is_artefact_stale`, for the same reason;
- the fdm validator's scan of all `represents` edges, a global scan rather than a lookup from one node;
- the dependency walk's index of dependents.

### 3. `describe` output
R2, swapping the I2C lines by role:
```
~ Net net_i2c "I2C bus" (electrical.i2c_bus) -- the board silkscreen had them swapped
  ~ net_i2c.members[prt_mcu_gpio_21].role: sda -> scl
  ~ net_i2c.members[prt_mcu_gpio_22].role: scl -> sda
```
R3, narrowing the pan servo's commanded range:
```
~ Component cmp_servo_pan "Pan servo" (purchased_part.servo) -- keep the cable clear of the base
  ~ cmp_servo_pan.prt_servo_pan_signal.command_range: 0 deg..180 deg -> 20 deg..160 deg
```
Both change sets apply cleanly. The first is also a test (`test_a_role_change_on_the_r2_bus_is_described`).

### 4. Friction log for v0.3
1. **Name clash.** The registry already had a `NetMember` dataclass for validators, so the pack-facing class had to be renamed (`NetPort`). Any pack code outside this repo that imported `NetMember` from the registry would break. None exists yet.
2. **`model_copy` skips validation.** Tests that built nets with `bus.model_copy(update={"members": (..., "prt_x")})` kept compiling after `members` became `NetMember`s and only failed at runtime. Lenient helpers built on `model_copy` hide type changes like this.
3. **Every member needs a role once a net type declares roles** (ADR-0009 decision 3). For I2C that forced a third role (`target`) whose only job is to say "a device". It works, but a net type that cares about one special member (a shaft's single `driver`) must also name a role for all the others. A "default role" on the net type would remove that, if the thinker wants it.
4. **Roles exist only on the model and in `NetContext`.** Generators do not get a `NetContext`, so `Net.ports_with_role` and `Net.role_of` were added on the node for the firmware read step. That gives two ways to ask, one with specs and owners and one with port IDs only.
5. **A single-point commanded range** (min == max) gives `firmware.servo_range_empty`. This is the existing `low >= high` check. A servo held at one angle is plausible but unsupported.
6. **Range of a ratio versus an angle.** `percent` and `degree` share pint's dimensionality. The isolated tag check catches this, and a test pins it, because a ratio range passing as an angle range would be a silent error.
7. **`ParameterValue` is an undiscriminated union** (`Quantity | QuantityRange | bool | int | float | str`). Pydantic's smart union tells `{"value", "unit"}` from `{"min", "max"}` correctly, but each new structured value type (ADR-0010's `Placement` is next) adds to the guessing. A `kind` tag on structured values would make it explicit, at the cost of the ADR-0011 JSON shape.

ADR-0010 against this code:
- Nothing here contradicts it. `QuantityRange` is the travel type it relies on, `linked(version, node_id, "placed_in")` will serve the parent lookup, and the diff and `describe` render any value with `__str__`, so a `Placement` needs only a good `__str__`.
- The one thing this task makes slightly harder is friction 7: `Placement` will be a third structured member of the same undiscriminated union.

## Tool and dependency versions
No new dependencies. Tools used here: Python 3.12 with the repo's locked environment (`uv sync`), and `just` 1.59.0 installed with `uv tool install rust-just` for this session only, since `just` was not on the image.

## Open issues and questions for the thinker
1. **Process finding codes**: is `process.missing_value` (and the rest of `process.*`) right, or did "same finding codes" mean the literal `component.*` codes?
2. **`firmware.input_missing`**: is a new code acceptable for a servo input without `command_range`, given that the firmware read step had no existing missing-input finding?
3. **Commanded range outside the servo's 0 to 180° travel**: it is still silently intersected, as with requirement targets before. Should a range that extends past the travel be an error, such as `firmware.range_outside_travel`, since it is now a design value?
4. **I2C roles**: is the `target` role right for devices, or should ADR-0009 allow members without a role on a net type with roles (a default role)? See friction 3.
5. **`NetPort` rename** of the registry's net member class: is that acceptable as pack-facing API?
6. **Net validators are skipped when roles are invalid**: confirm. The alternative is to run them anyway and make every validator defend against bad roles.
7. **`fdm.print` declares `layer_height` and `infill_percent`** as optional parameters alongside the required `printer_profile`. Keep them, or should the fixtures drop those values?
8. **Range text**: should `describe` print `20 degree..160 degree` (unabbreviated, as in ADR-0011) instead of the existing quantity abbreviation `20 deg..160 deg`?
9. **Docker-only acceptance**: `just fw-r2`/`just fw-r3` and the narrower-pan host test are verified only by CI's Docker job on this branch.

## Thinker decisions
The thinker accepted all nine recommendations (2026-12-10):
1. **Process finding codes**: keep `process.*`. It follows the per-node-type prefixes (`component.*`, `port.*`). No code change.
2. **`firmware.input_missing`**: accepted as a new code. It mirrors `mechanical.enclosure_input_missing`. No code change.
3. **Commanded range outside the servo's travel**: now an error, `firmware.range_outside_travel`, so the firmware never silently differs from the design (commit f370cf5).
   - Tests: `test_a_command_range_outside_the_servo_travel_is_an_error` (200..250, -10..170, 10..190) and `test_the_full_travel_is_allowed_and_a_single_angle_is_not`.
   - `docs/pack-interface.md` is updated.
4. **I2C `target` role**: keep it. Revisit a default role only if another net type hits the same friction. No code change.
5. **`NetPort` rename**: accepted as pack-facing API. No code change.
6. **Validators skipped on role errors**: confirmed, and recorded in ADR-0009 decision 3 (commit be4b5bc).
7. **`fdm.print` `layer_height` and `infill_percent`**: keep them as optional parameters. No code change.
8. **Range text**: keep `20 deg..160 deg`. ADR-0011's example is amended to match (commit 6c2bfe2).
9. **Docker-only acceptance**: resolved. CI's Sandbox images job passed on 56aabfd, including the R2/R3 firmware compile and host tests and the narrower-pan clamp test. The final acceptance item is therefore met through CI.
