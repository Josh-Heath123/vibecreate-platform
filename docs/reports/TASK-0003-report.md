# TASK-0003 report: Project model v0.2 revisions

Branch: task/0003-model-v0-2    Commits: 2b75166 (docs, cherry-picked) c729427 00a7738 8ab478e e727f44 6d8bdbb b9eccf2 b4c7b8d 0e25d08 dae9ccc; follow-ups 5f41291 993cf9b c11c112 50a279e ff5b5a8 2161088 (+ report update)    Date: 2026-12-08

## Summary
The model kernel now implements v0.2 (ADR-0007):
- deep immutability, using `FrozenDict` and tuples
- version stamping by `apply_change_set`
- a `Net` node
- registered connection and net types with boundary or coupled propagation
- a scoped `PackRegistrar` per pack
- pair-keyed compatibility rules, model validators, and `pack.rule_failed` with a strict mode
- requirements with a subject and a value or range target
- blocking only on new errors
- `parse_change_set`, a structured `diff`, and a `describe` that shows values
- the coupled change-impact walk and artefact staleness
- the new unit aliases

R1, R2 (new) and R3 build from empty through change sets with zero findings. `just check` passes with 227 backend tests (138 before TASK-0003, 221 before the thinker follow-ups).

All acceptance criteria are met, with one agreed change: the TASK-0002 R3 expected set lost two nodes (`cmp_web_app` and `con_firmware_api__web_app_api`). The spec's walk can't produce them; I stopped and asked before changing the expectation, as §7.4 requires (see Deviations).

## Files changed
- `backend/src/vibecreate/core/model/frozen.py` (new): `FrozenDict`, a read-only, hashable mapping. It validates from any mapping, serialises to a plain object, and its JSON Schema is `object`. Every mutation attempt raises `TypeError`. Deep copy and pickle work through `__reduce__`.
- `core/model/nodes.py`:
  - Removed `Parameter.name`, `Port.domain` and `Artefact.inputs`.
  - Added `created_in`/`updated_in` on `NodeBase`, the `Parameters` alias, and `Net`.
  - Added `Subject`, `ValueTarget` and `RangeTarget` (the `Target` union is discriminated on `kind`). `Comparison` is now `lt|le|eq|ge|gt`.
  - Every list became a tuple and every dict a `FrozenDict`.
- `core/model/edges.py`:
  - Removed `connects`; added `interfaces_with` (no dependency) and `produces` (dependency, Process -> Component).
  - Added `Edge.input_version`.
- `core/model/ids.py`: added the `net` prefix.
- `core/model/units.py`:
  - 13 new dimensions and aliases.
  - The pint-private access is isolated in `tagged_powers()`. Information and DataRate use it too.
  - Added `is_offset_unit`, `same_dimension`, and temperature absolute/delta handling.
- `core/validation/findings.py`: `node_ids`/`port_ids` are tuples; added `Finding.key` (the identity), `info()`, and `port_ids=` on the helpers.
- `core/packs/registry.py`: rewritten.
  - `PackRegistry(strict=)`, `for_pack()`, `PackRegistrar` and `RegistryError`.
  - Pack-stamped specs, including `ConnectionTypeSpec`, `NetTypeSpec` and `ProcessKindSpec`.
  - Contexts: `ConnectionContext`, `NetContext`/`NetMember` and `ValidatorContext`.
  - `rules_for()` and `validators`. The old `register_*` methods and `has_process_kind` are gone (callers updated).
- `core/model/project.py`: `ProjectVersion` uses tuples, with new `nets()` and `ports_by_id()`. `validate` gained checks for:
  - connection types and domains
  - `max_connections`
  - nets
  - `input_version`
  - requirement evaluation
  - model validators
  - the `pack.rule_failed` wrapper
- `core/model/changes.py`:
  - Version stamping, and blocking only on new errors (`ApplyResult.findings/new_errors/pre_existing_errors`).
  - `parse_change_set`, plus `diff`/`VersionDiff`/`NodeDiff`/`EdgeDiff`/`ValueChange` and `node_changes`.
  - `describe` now shows values. Removal checks cover nets.
- `core/model/dependencies.py`: `NodeChange`, `Impact`, `impact()`, `changes_between()`, the v0.2 `affected_by()` and `is_artefact_stale()`.
- `backend/tests/fixtures/`:
  - `fixture_pack.py` uses the registrar, adds connection types, net types and net validators, and has pair-keyed rules. The port-pair check is now a model validator.
  - `builders.py` adds `net()`, `edge(..., input_version)` and `replace_node()` (lenient), and `apply_all` now fails on any error.
  - `r1_enclosure.py` and `r3_pan_tilt.py` are migrated.
  - `r2_data_logger.py` is new.
- `backend/tests/conftest.py`: strict registry; new `r2` fixture.
- `backend/tests/test_*.py`: migrated, plus the new tests listed under Acceptance criteria.
- `docs/glossary.md`: Boundary propagation, Coupled propagation, Net and `produces`; Connection now mentions its registered type.
- `docs/project-model.md`, `docs/pack-interface.md`, ADR-0007 and the task file: cherry-picked unchanged from local commit 95ee4b1 (see Decision 1).

## Decisions made
1. **Base branch.** Local `main` was behind `origin/main`, which already holds the TASK-0002 merge (PR #2). I fast-forwarded local `main` to it and branched from there. The v0.2 docs commit (95ee4b1, "docs: model v0.2, ADR-0007, TASK-0003") existed only on the local, unpushed `task/0002-model-kernel` branch, so I cherry-picked it as 2b75166.
2. **`affected_by(version, changes, registry)`.** Propagation lives on registered connection and net types, so the walk needs the registry. The spec's signature has only two arguments. I also added `impact()`, which returns `Impact(changed, affected)`. The tests use it to show which nodes became *changed* through coupling and which are only *affected*. `affected_by` returns both minus the input nodes.
3. **Changed Connection/Net nodes** (the spec says nothing about this): a changed connection or net affects the components it links. It does not make them changed.
4. **`changes_between`:** the properties of an added or removed port count as changed. Removed nodes are reported, but the walk ignores IDs that are not in the version it walks.
5. **Rule ordering:** a rule registered for `(A, B)` gets `port_a` of type A, whatever order the connection lists its ports in. This removes the old `_ordered` boilerplate. For a pair of equal types, the connection order is kept. A rule's name is its `__name__`; a net validator's name is `"<net_type> validator"`.
6. **`ValidatorContext`** gives `port_types`, `port_owners` and `invalid_ports` (read-only snapshots), not the registry itself.
7. **Pack rule findings** get the connection or net ID and the component IDs prepended, and the ports appended. That way the identity includes them.
8. **Finding codes added:**
   - Edges: `edge.input_version_missing`, `edge.input_version_not_allowed`.
   - Connections and ports: `connection.unregistered_type`, `connection.domain_not_allowed`, `port.max_connections`, `port.multiple_nets`.
   - Nets: `net.unregistered_type`, `net.unknown_port`, `net.duplicate_member`, `net.member_type_not_allowed`.
   - Requirements: `requirement.subject_missing` (error), `requirement.unevaluable` (info), `requirement.not_a_quantity` (error), `requirement.dimension_mismatch` (error), `requirement.unmet` (warning).
   - Packs and input: `pack.rule_failed` (error), `schema.invalid` (error).

   Removed: `port.domain_mismatch` (ports no longer store a domain).
9. **Requirement details:**
   - A subject port that does not exist is `requirement.subject_missing`; I treat it like a missing node.
   - A string or bool subject value is `requirement.not_a_quantity`.
   - Plain numbers count as dimensionless.
   - The dimension check uses `same_dimension`, so angles, bits and ratios are not comparable.
   - `eq` uses `math.isclose`. Range bounds are inclusive.
10. **Relation fields removed:** only `Artefact.inputs` existed. `Instruction.references` and `Test.verifies` were never fields (TASK-0002 decision 2). Kept on purpose: `Connection.port_a/port_b`, `Net.members` and `Requirement.subject` define the object itself rather than relate it to another one.
11. **Diff paths** are structured tuples. Rendered labels:

    | Change | Label |
    | --- | --- |
    | Field | `name` |
    | Parameter | `parameters.<name>` |
    | Port field | `<port id>.<field>` |
    | Port property | `<port id>.<property>` (the spec's example form) |
    | Added or removed port | `<port id>` |

    `ValueChange.before/after` are typed `Any`, so values serialise to JSON for the UI but do not load back as typed models.
12. **Temperature:** the absolute alias rejects `delta_*` units (a check on the name prefix). Offset detection is public pint: an offset unit's zero is not zero in base units.
13. **Fixture modelling:**
    - Threads are string properties (`thread="M3"`), as in the spec's `describe` example. The clearance rule parses the nominal diameter.
    - `printed_part` gained an optional `max_extent`; `firmware_module` an optional `log_interval`; `power_input` an optional `current_draw`.
    - SPI targets have `max_connections=1`.
14. **Requirement subjects are set in a later change set** (friction #1): R1 and R2 add the subjects with `UpdateNode` in the components change set.
15. **`apply_all` now also fails on pre-existing errors**, so "zero errors" for R1 to R3 is enforced on every intermediate version.
16. **Commits:** the core changes depend on each other, so only the series as a whole (from b9eccf2 on) passes `just check`. The intermediate commits are grouped by concern.

ADR candidates: decisions 2 and 3 (they extend the spec's change-impact section), and friction #2 and #7.

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` | pass: Ruff clean, mypy strict (49 files, no issues), import contracts 2 kept / 0 broken, pytest 227 passed with warnings as errors, Vitest 3 passed (run after each follow-up commit) |
| `grep -rn "type: ignore" backend/src backend/tests` | no hits |
| `grep -rniE "servo\|tilt\|enclosure\|printed\|fdm\|pwm\|gpio\|mcu\|screw\|insert\|board\|display\|button\|firmware\|stepper\|heat_set\|web_app\|i2c\|sensor\|pulley\|belt\|thread\|usb" backend/src/vibecreate/core/` | 2 hits. `core/jobs/__init__.py:1` (predates TASK-0002; names a build discipline). `core/model/units.py:173`, the `Length` docstring "also used for thread pitch and lead", which is the spec's wording for a dimension, not a product. Two docstring examples in `changes.py` that used `cmp_board`/`thread` were made generic. |

## Acceptance criteria
- [x] `just check` passes, warnings as errors (see above).
- [x] R1, R2 and R3 build from empty through change sets with zero errors (zero findings at all), and JSON round-trip and JSON Schema succeed:
  - `test_reference_products.py::test_builds_from_empty_through_change_sets_only[r1,r2,r3]` and `::test_validates_with_no_findings[r1,r2,r3]`
  - `test_model_project.py::test_reference_products_round_trip_through_json[r1,r2,r3]` and `::test_json_schema_generation` (which also asserts that `parameters` is `object` and `ports`/`nodes` are `array`)
- [x] Mutating nested mappings or sequences on a loaded model raises: `test_model_nodes.py::test_nested_mappings_and_sequences_are_immutable`. It covers 13 attempts on R2 loaded from JSON: parameters, port properties, ports, net members, nodes, edges, and the FrozenDict internals.
- [x] Rejection tests (`test_model_changes.py` unless noted):
  - `test_rejects_unregistered_connection_type`
  - `test_rejects_connection_type_for_the_wrong_domain`
  - `test_rejects_max_connections_exceeded`
  - `test_rejects_a_port_in_two_nets`
  - `test_rejects_a_port_type_that_is_not_a_net_member_type`
  - `test_rejects_generated_from_without_input_version` (also covers `input_version` on a non-`generated_from` edge)
  - `test_rejects_requirement_dimension_mismatch`
  - `test_registry.py::test_registering_a_name_twice_is_an_error` (parametrised over all 7 registration kinds)
  - Also: `test_net_membership_does_not_count_toward_max_connections` and `test_net_structure_findings`.
- [x] `pack.rule_failed`: `test_a_crashing_rule_becomes_a_finding` (non-strict, for a pair rule and a model validator; it also shows the same failure is not new on the next change set), `test_a_crashing_net_validator_becomes_a_finding`, and `test_a_crashing_rule_raises_in_strict_mode`.
- [x] New errors only: `test_a_version_with_a_known_error_accepts_an_unrelated_change`. A stricter validator registered after R1 was built gives two known errors. An unrelated change is accepted with them listed in `pre_existing_errors`, and a change adding a third error of the same code on another node is rejected. Also `test_warnings_never_block`.
- [x] Impact tests (`test_model_dependencies.py`):
  - `test_r1_board_thread_change`
  - `test_transmission_chain_belt_pitch_change`
  - `test_r3_pan_servo_change` (expectation changed by two nodes, with agreement; see Deviations)
  - `test_artefact_becomes_stale_when_an_input_is_updated`
  - Also: coupling and intersection, nets, affected-never-crosses, and `changes_between` unit tests.
- [x] Net validators fire: `test_duplicate_i2c_address_is_an_error` (names both ports) and `test_power_rail_budget_is_an_error`.
- [x] `describe` output for an R2 change set with value changes, below (`test_describe_r2_change_set_with_values`).

### `describe()` output: R2 "use the sensor's second address and log every 5 s"
```
~ Component cmp_sensor "Temperature and humidity sensor (ADDR high)" (purchased_part.sensor) -- ADDR pin tied high
  ~ cmp_sensor.name: Temperature and humidity sensor -> Temperature and humidity sensor (ADDR high)
  ~ cmp_sensor.prt_sensor_i2c.address: 68 -> 69
~ Component cmp_firmware "Logger firmware" (firmware_module) -- finer logging
  ~ cmp_firmware.parameters.log_interval: 10 s -> 5 s
+ Decision dec_sensor_address "Sensor at 0x45" -- record why
+ Edge edg_dec_sensor_address__references__cmp_sensor: dec_sensor_address "Sensor at 0x45" --references--> cmp_sensor "Temperature and humidity sensor (ADDR high)" -- about
```

## Reference products

### Counts
| | Nodes | Edges | Connections | Nets | Ports | Change sets |
| --- | --- | --- | --- | --- | --- | --- |
| R1 enclosure | 42 (3 req, 3 fn, 14 cmp, 16 con, 2 prc, 3 ins, 1 tst) | 26 | 16: 8 fastened, 4 press_fit, 3 panel_mount, 1 snap_fit | 0 | 28 | 4 |
| R2 data logger | 32 (3 req, 4 fn, 11 cmp, 4 net, 4 con, 2 prc, 3 ins, 1 tst) | 29 | 4: 1 electrical wire (SPI), 1 data http, 1 panel_mount, 1 snap_fit | 4: I2C bus (4 members), 5 V rail (2), 3.3 V rail (6), GND (7) | 27 | 4 |
| R3 pan-tilt | 43 (4 req, 3 fn, 3 sub, 9 cmp, 13 con, 3 prc, 1 dec, 1 iss, 4 ins, 2 tst) | 51 | 13: 8 wire, 2 pocket_fit (press_fit before follow-up 2), 2 spline, 1 http | 0 | 22 | 4 |

### R2 outline
- **Requirements**, each with a subject and evaluated (all met):
  - Logging interval: `cmp_firmware.log_interval <= 60 s` (10 s).
  - Battery-free USB power: `cmp_usb_supply.prt_usb_supply_5v.voltage` in 4.75 to 5.25 V (a port-property subject with a range target).
  - Enclosure fits printer: `cmp_enclosure_base.max_extent <= 220 mm`.
- **Functions:** measure, log, show, view remotely.
- **Electronics:**
  - MCU (I2C controller, SPI controller, 3.3 V input at 80 mA).
  - Sensor at 0x44, RTC at 0x68, display at 0x3C, all on `net_i2c`.
  - SD card on SPI (connection; `spi_target` has `max_connections=1`).
  - USB 5 V supply (500 mA) and regulator on `net_5v`.
  - Regulator 3.3 V output (300 mA) and five loads on `net_3v3` (203 mA in total).
  - All grounds on `net_gnd`.
- **Software:** firmware (HTTP server, `depends_on` all five devices) and web dashboard (HTTP client).
- **Enclosure:** printed base and lid; display bezel in the lid window, lid snap-fit to base.
- **Guide:** two `fdm_print` processes (`produces`), instructions print / wire / flash-and-close, and a logging test that verifies the interval requirement.

### Transmission chain (test only)
The chain is motor shaft -> pulley 1 bore (`shaft_fit`, coupled on `bore`) -> belt (`belt_mesh`, coupled on `pitch`) -> pulley 2 -> carriage axle (`shaft_fit`). Changing the belt pitch from 2 to 3 mm with a change set, then running `changes_between` and `impact`:
- changed: `{cmp_belt, cmp_pulley_1, cmp_pulley_2}`, all on `{pitch}`
- affected only: the motor, the carriage and the four connections

## Friction log (v0.2)
Each item: what was ambiguous or awkward → what I did → suggested change to `docs/project-model.md` (not changed).

1. **Requirement subjects can't be set before the component exists.** Requirements are captured first (change set 1), and a missing subject node is an error. → R1 and R2 set subjects with `UpdateNode` in the components change set. → Either allow a dangling subject as `requirement.unevaluable` (info), or state the ordering explicitly. An AI proposing requirements will hit this.
2. **Coupling is per node, not per port.** Changing one mounting hole's thread marks all four screws changed, because the changed set is attached to the board, not to the hole. → Implemented as specified; the R1 test changes all four holes. → Carry `(port_id, property)` pairs and cross only connections and nets on the changed ports. Needed for large boards and MCUs, where a change to one pin would otherwise couple across every coupled link.
3. **Coupled property names must match on both sides.** The insert-to-boss press fit is coupled on `outer_diameter`, but the boss's property is `hole_diameter`. A change to the boss hole therefore never crosses to the insert, only a change to the insert's body does. → Left as is; the R1 test does not depend on it. → Let `coupled_properties` map per port type (for example `{insert_body: outer_diameter, insert_boss: hole_diameter}`), or document that packs must use one shared name.
4. **The walk needs the registry** (decision 2) → added a third argument. → Fix the signature in the spec.
5. **Affected-only nodes never cross connections.** This is why R3's web app dropped out: the firmware depends on the servo, but a servo change does not reach the firmware's API. That is the intended conservative behaviour, but it under-reports in exactly the firmware-to-app case. → As specified. → Consider letting a dependency edge carry a "changed" status (for example, `derived_from` means "regenerate") rather than only "affected".
6. **Changed Connection/Net nodes** are not covered by the rules → decision 3. → Add the rule to the spec.
7. **`pack.rule_failed` identity is too coarse.** Identity is `(code, node_ids, port_ids)`. Two different rules crashing on the same connection share an identity. Every crashing model validator has `node_ids=()`, so a second, different validator that starts crashing is not "new" when one already crashes. → As specified. → Include the pack and rule in the identity, for example in the code (`pack.rule_failed.<pack>.<rule>`) or as a `rule` field.
8. **Identity ignores severity growth.** A rail budget that goes from 0.4 A over to 2 A over is the same finding, so it is never new. → As specified. → Acceptable, but worth stating.
9. **A port-pair whitelist can't be a pair-keyed rule.** "Only listed port-type pairs may connect" must see every connection. → A model validator in the fixture pack, which skips cross-domain pairs (core already reports those). → Let connection types declare allowed port-type pairs, as net types declare member types.
10. **Net validators duplicate pair logic.** The voltage-range check exists as a pair rule for R3's wires, but R2's rails are nets, and the rail validator only checks the budget. → R2 checks the budget only. → Fine for packs, but a pack will want one function usable for both.
11. **`UpdateNode` always stamps `updated_in`,** even when the node is unchanged, which makes artefacts stale. → As specified. → Stamp only when `node_changes` is non-empty.
12. **One subject per requirement.** "Each printed part fits the printer" applies to both base and lid; only the base is the subject. → One subject. → Allow several subjects, or say one requirement per subject.
13. **Diff label ambiguity:** a port property named `name` or `port_type` renders the same as the port field. → Structured paths avoid it in data; only the text is ambiguous. → Minor.
14. **Edge node-type table.** The spec's table is "typical". I followed it for `interfaces_with` and `produces`, and kept the TASK-0002 sets for the rest: `part_of` allows functions, `verifies` allows functions, `references` allows constraints. → Decide whether the table is normative.
15. **pint internals.** Information (bits) is also dimensionless in pint, so the angle trick is now a "tagged units" check (radian, bit) in `tagged_powers()`. A test pins pint's behaviour (`test_pint_still_treats_angles_and_information_as_dimensionless`). Temperature absolute versus delta relies on the `delta_` prefix in names.

### Proposed changes to `docs/project-model.md`
- Change impact: `affected_by(version, changes, registry)`; a changed Connection/Net affects its ends; added or removed ports count their properties as changed.
- Requirements: how subjects interact with change-set ordering (#1); one versus several subjects (#12).
- Finding identity for `pack.rule_failed` (#7).
- Whether the edge table is normative (#14).

## R4 (motorised linear automation): what core would still need
- **Nothing structural.** The transmission-chain test is built through change sets with only pack registrations, and the walk behaves as intended.
- **Constraint and derived-parameter evaluation** (deferred by ADR-0007) is the real gap: steps/mm = steps/rev x microsteps / (teeth x pitch). Until then, R4's constraints stay text.
- **Per-port coupling** (friction #2) matters for a stepper driver board with many pins, less so for the mechanical chain.
- **Units:** a lead of `8 mm/turn` fails the `Length` check (`turn` carries a radian power of -1), and `mm/rev` is not a pint unit at all. The spec says Length is used for pitch and lead, so lead must be entered as `8 mm`. LinearVelocity and Acceleration now exist.

## Deviations from the task
- **§7.4, R3 expectation:** the TASK-0002 R3 test can't pass unchanged under the spec's algorithm. The v0.2 result equals the old expected set minus `cmp_web_app` and `con_firmware_api__web_app_api`: the firmware is only affected, through `depends_on` → servo, so its HTTP connection is not crossed (friction #5). I stopped and asked. The user chose to follow the spec and update the expectation. The test also asserts those two nodes are excluded, and the tilt-chain disjointness is unchanged.
- **`affected_by` has a third argument** (`registry`). It is required, because propagation lives in the registry.
- **The registry's old `register_*` methods were removed** rather than kept alongside the registrar. §3.1 allows this; all callers were test code.

## Tool and dependency versions
No new dependencies. Unchanged: pint 0.26.2, Pydantic 2.14.4, mypy 2.4.1, Ruff 0.17.6, pytest 9.2.0.

## Thinker follow-ups
The thinker decided four open questions after reading this report. Each is one commit, and `just check` passed after each.

1. **Per-port coupling** (friction #2), 5f41291.
   - `NodeChange` gains `changed_ports` (port ID -> property names). `changed_properties` is their union: filled in when omitted, and a mismatch raises `ValueError`. `changes_between` fills `changed_ports`.
   - From a changed node with `changed_ports`, the walk couples only across connections and nets on ports whose coupled properties changed. A node reached through coupling, or given without `changed_ports`, stays component-level.
   - Test `test_r1_one_hole_thread_change_couples_only_through_that_hole`: changing hole 1's thread makes `cmp_screw_1` and `cmp_insert_1` changed. Screws 2 to 4 are only affected, and inserts 2 to 4 are not reached. The same test shows that without `changed_ports` all four screws couple.
2. **Coupled property names stay a pack convention** (friction #3), 993cf9b.
   - New warning `connection.coupled_property_missing` for a port on a coupled connection or net that lacks a coupled property. I used the same code for nets, as the decision says. It names the connection or net, the owner and the port.
   - Fixtures now follow the convention. The R1 insert boss property is `outer_diameter` (was `hole_diameter`), so a boss change now crosses to its insert. The R3 servo pockets use a new boundary type `mechanical.pocket_fit` instead of `press_fit`, because body/pocket ports have `size`, not `outer_diameter`. R1 to R3 still validate with zero findings.
   - Test: `test_coupled_links_warn_about_ports_without_the_coupled_property`.
3. **`Finding.rule`** (friction #7), c11c112.
   - `rule: str | None` (`"<pack>:<rule name>"`) is part of `Finding.key`. `pack.rule_failed` sets it; the helpers accept `rule=`.
   - Test `test_a_second_crashing_validator_is_a_new_error`: one validator always crashes, and a second crashes only once `fn_mount` exists. Adding `fn_mount` is rejected with exactly that second failure as a new error, while the first stays pre-existing.
4. **No-op updates** (friction #11), 50a279e.
   - An UpdateNode equal to the current node, ignoring the stamps, is skipped: no stamp, and a `change.noop` info finding.
   - If every operation is a no-op, `ApplyResult.version` is the input version itself (no new version), with `ok` true.
   - Test `test_noop_updates_keep_artefacts_fresh`: an all-no-op change set returns the same version, and a mixed change set creates a new version but leaves the base's `updated_in` alone. In both cases the generated artefact stays fresh.

Also:
- ff5b5a8: the `Length` docstring and the spec say pitch and lead are entered as a Length per revolution (`8 mm`, not `8 mm/turn`). Test: `test_pitch_and_lead_are_lengths_per_revolution`.
- 2161088: `docs/project-model.md` and `docs/glossary.md` updated as approved. That covers `affected_by(..., registry)`, `impact`, `changed_ports`, per-port coupling, changed Connection/Net nodes, the coupled-property convention and warning, finding identity with `rule`, no-op updates, requirement subjects and change-set order, and pitch/lead. The edge-table question (friction #14) and multiple subjects (#12) were not decided, so the spec is unchanged on those.

Friction #2, #3, #7 and #11 are resolved, as are proposed spec changes for #4 and #6.

## Open issues and questions for the thinker
Questions 1, 2, 4 and 6 below were decided (see Thinker follow-ups). Still open: 3, 5 and 7, plus friction #12 and #14.

1. Per-port coupling instead of per-node (friction #2), before R4 or the electronics pack?
2. `coupled_properties` per port type, or one shared property name (friction #3)?
3. Should some dependency edges propagate "changed" rather than "affected" (friction #5), for example firmware to app?
4. `pack.rule_failed` identity: include pack and rule (friction #7)?
5. Allow dangling requirement subjects as `unevaluable` (friction #1)?
6. Skip `updated_in` stamping for no-op updates (friction #11)?
7. Should connection types declare allowed port-type pairs (friction #9)?
