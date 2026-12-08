# TASK-0002 report: Project model kernel (v0)

Branch: task/0002-model-kernel    Commits: 9fbac39 76755e5 52f6723 8fdb025 11d3f3d (+ this report)    Date: 2026-12-08

## Summary
`vibecreate.core` now has a pure, in-memory project model: unit-checked quantities (pint),
prefixed IDs, twelve immutable node types with ports, the edge-rule table, an empty pack
registry, whole-version validation with findings, pure change-set application with a
text diff, and the dependency walk. R1 and R3 are built from an empty version through
change sets only, using a test-only fixture pack, and validate with zero findings. All
acceptance criteria are met and `just check` passes. The friction log below is the main
output of the design review. The biggest items are the dependency-walk semantics across
connections (#1) and the fields-versus-edges overlap (#2).

## Files changed
- `backend/pyproject.toml`, `backend/uv.lock`: `pint` runtime dependency, `httpx` replaced by
  `httpx2` (dev), `filterwarnings = ["error"]` for pytest.
- `backend/src/vibecreate/core/model/units.py`: shared `ureg`, `Quantity` (frozen model,
  `{"value", "unit"}`), the `DIMENSIONS` table and 12 dimension-checked aliases.
- `backend/src/vibecreate/core/model/ids.py`: `PREFIXES`, `new_id` (`secrets`), `has_prefix`, `require_prefix`.
- `backend/src/vibecreate/core/model/nodes.py`: `Parameter`, `Port`, `NodeBase` and the 12 node
  types, discriminated `Node` union.
- `backend/src/vibecreate/core/model/edges.py`: `Edge`, `EdgeRule`, `EDGE_RULES` (the one table),
  `DEPENDENCY_EDGE_TYPES`.
- `backend/src/vibecreate/core/validation/findings.py`: `Finding`, `error`/`warning`, `has_errors`.
- `backend/src/vibecreate/core/packs/registry.py`: `PackRegistry`, `PropertySpec`,
  `PortTypeSpec`, `ComponentKindSpec`, `CompatibilityRule`.
- `backend/src/vibecreate/core/model/project.py`: `ProjectVersion`, `empty_version`, `validate`.
- `backend/src/vibecreate/core/model/changes.py`: operations, `ChangeSet`, `ApplyResult`,
  `apply_change_set`, `describe`.
- `backend/src/vibecreate/core/model/dependencies.py`: `affected_by`.
- `backend/tests/fixtures/`: `fixture_pack.py` (test-only pack), `builders.py` (helpers),
  `r1_enclosure.py`, `r3_pan_tilt.py`.
- `backend/tests/conftest.py`: `registry`, `r1`, `r3` pytest fixtures.
- `backend/tests/test_model_{units,ids,nodes,edges,project,changes,dependencies}.py`,
  `test_registry.py`, `test_reference_products.py`: 119 new tests (138 in total).
- `docs/tasks/TASK-0002-model-kernel.md`: committed (it was untracked).

## Decisions made
1. **Branched from `task/0001-foundations`, not `main`.** `main` does not yet contain the
   12 TASK-0001 commits, and this task depends on them. Rebase onto `main` after PR #1 merges.
2. **Relations are edges only.** The task lists `Instruction (order, text, references)` and
   `Test (text, verifies)`. I read `references` and `verifies` as the edge types with the
   same names, not as node fields, so validation, the removal check and the dependency
   walk all work from one mechanism. `Artefact.inputs` stays a field because it carries
   versions (see friction #2).
3. **Edge direction convention:** for a dependency-carrying edge, *source depends on target*
   (`tst --verifies--> req`, `art --generated_from--> cmp`). `part_of` and `connects` do not
   carry dependency; all other types do.
4. **Dependency walk crosses a connection only once** (see `dependencies.py` docstring and
   friction #1). Without this rule, any change to R3 marks the whole product stale.
5. **`Quantity` is a frozen Pydantic model** (`value: float`, `unit: str`), not a wrapped
   `pint.Quantity`. That keeps model equality, immutability and JSON Schema simple. Units
   are normalised to pint's long names (`mm` becomes `millimeter`) so round trips are exact.
   It accepts a `pint.Quantity` as input; `to_pint()` converts back.
6. **One `DIMENSIONS` table** serves both the annotated aliases (`Length`...) and pack
   specs (`PropertySpec(kind="quantity", dimension="voltage")`). That is how a wrong
   dimension in a change set becomes a finding (`port.value_dimension`,
   `component.value_dimension`), not only a Pydantic error.
7. **The registry also has `register_process_kind`.** Requirement 3.6 says `Process.kind`
   is validated against the registry, but section 4 lists no method for it.
8. **Component kinds and port types carry property specs** (`PropertySpec`: kind,
   dimension, required). Missing required → error. Wrong kind or dimension → error.
   Unknown property → warning.
9. **Compatibility rules only see ports that passed their own spec checks.** This
   came out of a test: a mm value in a voltage property made the fixture rule's pint
   comparison raise `DimensionalityError` and crashed `apply_change_set`. Rules may now
   rely on the spec. Findings from rules get the connection ID and both component IDs
   prepended.
10. **Core adds two domain-agnostic checks:** a port's `domain` must match its registered
    type's domain, and connected ports must share a domain.
11. **IDs:** prefixes are enforced when a node, port, edge or change set is built. The
    suffix may be readable (`cmp_servo_pan`) or random (`new_id`). Constraint uses `cst_`,
    which the task list did not include. `project_id` is a free string.
12. **Validation is whole-version:** `apply_change_set` validates the full resulting
    version, so a version that already has errors blocks every change set (friction #12).
13. **`describe` format:** `+`/`~`/`-`, node label, then ` -- <reason>`. Updates list the
    names of the changed fields.
14. **Small typing choices:** `Requirement.comparison` is one of `< <= == >= >`, and target
    and comparison are given together or not at all. `Issue.severity` is low, medium or
    high. `Instruction.order >= 1`. The `Test` node class sets `__test__ = False` so pytest
    does not try to collect it (that would raise a warning, which is now an error).
15. **Fixtures are imported as `fixtures.*`.** pytest's default rootdir import puts
    `tests/` on the path, and mypy resolves it unchanged, so no config was needed.

ADR candidates: #2 and #4 (both change how `docs/project-model.md` reads).

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` | pass: Ruff clean, mypy strict 47 files no issues, import contracts 2 kept 0 broken, pytest 138 passed with warnings as errors, Vitest 3 passed |
| `uv run pytest -q` (backend) | 138 passed in 0.46 s |
| `grep -rniE "servo\|pan\|tilt\|enclosure\|printed\|fdm\|pwm\|gpio\|mcu\|screw\|insert\|board\|display\|button\|firmware\|stepper\|heat_set\|web_app" backend/src/vibecreate/core/` | one hit: `core/jobs/__init__.py:1: """Sandboxed job runner for CAD generation and firmware builds."""`. This line predates this task (TASK-0001) and names a build discipline, not a product. Nothing in the new code matches. |

## Acceptance criteria
- [x] `just check` passes with pytest warnings as errors (`filterwarnings = ["error"]`). With
  `httpx2` no warnings remain, so no third-party warning had to be ignored.
- [x] R1 and R3 build from empty through change sets and validate with zero errors (zero
  findings at all): `test_reference_products.py::test_builds_from_empty_through_change_sets_only`,
  `::test_validates_with_no_findings`.
- [x] Round-trip JSON equality for both fixtures and JSON Schema generation:
  `test_model_project.py::test_reference_products_round_trip_through_json`, `::test_json_schema_generation`.
- [x] Invalid change sets are rejected with specific findings (`test_model_changes.py`):
  - wrong unit dimension → `port.value_dimension` (`test_rejects_wrong_unit_dimension`)
  - unregistered port type → `port.unregistered_type` (`test_rejects_unregistered_port_type`)
  - incompatible connection → `fixture.incompatible_port_types` (PWM output to power input),
    `fixture.logic_level_too_low` (3.3 V into flagged 5 V-only), `fixture.thread_mismatch`
    (M3 screw into M4 insert), plus `fixture.voltage_out_of_range` and `connection.domain_mismatch`
  - dangling edge → `edge.dangling` (`test_rejects_dangling_edge`)
  - removing a connected node → `change.remove_linked_node` + `change.remove_connected_node`
    (`test_rejects_removing_a_connected_node`); allowed when the same change set removes them
  - disallowed edge type → `edge.type_not_allowed`
- [x] `affected_by` on R3 for the pan servo: exact set asserted in
  `test_model_dependencies.py::test_r3_pan_servo_change`, with no overlap with the tilt chain
  (tilt servo, tilt bracket, its print process, tilt sweep test, and the tilt servo's five
  connections). The set: pan servo's 5 connections; `cmp_base`, `cmp_pan_bracket`, `cmp_mcu`,
  `cmp_supply`; `cmp_firmware` (depends on the servo and the MCU) and across its API
  `con_firmware_api__web_app_api`, `cmp_web_app`; `prc_print_base`, `prc_print_pan_bracket`;
  `ins_r3_print`, `ins_r3_pan`, `ins_r3_tilt`, `ins_r3_wire`; `tst_pan_sweep`; `dec_servos`;
  `iss_torque_margin`.
- [x] `describe()` output for an R3 change set: below (`test_describe_renders_one_line_per_operation`).
- [x] No product-specific names under `src/vibecreate/core/`: grep above.
- [x] Testing requirements: unit tests per module. The purity test
  (`test_apply_never_mutates_its_inputs`) runs 200 random mixed valid/invalid change sets
  against R3 and checks that neither the input version (JSON and node identity) nor the
  change set changed. It also asserts that both outcomes, applied and rejected, occurred.

### `describe()` output: R3 "upgrade pan servo" change set
```
~ Component cmp_servo_pan "Pan servo (metal gear)" (purchased_part.servo): name, parameters -- torque margin was unverified
+ Test tst_pan_torque "Pan torque check" -- check the new margin
+ Edge edg_tst_pan_torque__verifies__req_payload: tst_pan_torque "Pan torque check" --verifies--> req_payload "Payload" -- what it checks
+ Edge edg_tst_pan_torque__references__cmp_servo_pan: tst_pan_torque "Pan torque check" --references--> cmp_servo_pan "Pan servo (metal gear)" -- uses
- Edge edg_iss_torque_margin__references__cmp_servo_pan: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_pan "Pan servo (metal gear)" -- issue resolved
- Edge edg_iss_torque_margin__references__cmp_servo_tilt: iss_torque_margin "Servo torque margin unverified" --references--> cmp_servo_tilt "Tilt servo" -- issue resolved
- Edge edg_iss_torque_margin__references__req_payload: iss_torque_margin "Servo torque margin unverified" --references--> req_payload "Payload" -- issue resolved
- Issue iss_torque_margin "Servo torque margin unverified" -- replaced by tst_pan_torque
```

## Reference products

### Counts
| | Nodes | Edges | Connections | Ports | Change sets |
| --- | --- | --- | --- | --- | --- |
| R1 enclosure | 42 (3 req, 3 fn, 14 cmp, 16 con, 2 prc, 3 ins, 1 tst) | 26 | 16 (all mechanical) | 28 | 4 |
| R3 pan-tilt | 43 (4 req, 3 fn, 3 sub, 9 cmp, 13 con, 3 prc, 1 dec, 1 iss, 4 ins, 2 tst) | 51 | 13 (4 mechanical, 8 electrical, 1 data) | 22 | 4 |

### R1 outline
- Requirements: internal clearance >= 2 mm, wall thickness >= 2 mm, printed part <= 220 mm (build volume).
- Functions: hold board, expose display, expose buttons. Base realises "hold"; lid realises both "expose" functions; both parts satisfy all three requirements.
- Components: board (4 clearance-hole ports, 3.2 mm), display (panel mount 30 x 15 mm), 2 buttons (6 x 6 mm), printed base (4 insert bosses + rim), printed lid (window, 2 button holes, rim), 4 M3 screws, 4 M3 heat-set inserts (thread + body ports).
- Connections, per corner: board hole to screw, screw to insert thread, insert body to base boss (12). Also display to lid window, 2 buttons to lid holes, lid rim to base rim.
- Processes: `fdm_print` for base and lid (each `depends_on` its part). Instructions: print, fit inserts, assemble. Test: fit check (verifies clearance, references board).

### R3 outline
- Requirements: pan >= 180 deg, tilt >= 90 deg, payload >= 150 g, move time <= 1 s. Functions pan, tilt, control from browser; subsystems pan axis, tilt axis, control.
- Mechanical chain: base pocket holds pan servo body; pan servo horn (25 T spline) turns pan bracket; pan bracket pocket holds tilt servo; tilt servo horn turns tilt bracket.
- Electrical: MCU GPIO 18 and 19 (3.3 V PWM out) to the servo signals; 5 V supply (3 A) to both servo power inputs (4.8-6 V) and the MCU 5 V input; common ground from the supply to both servos and the MCU.
- Software: firmware (`http_server` port) to web app (`http_client`). Firmware `depends_on` the MCU and both servos.
- Processes: `fdm_print` for the 3 printed parts. Decision: servos over steppers (2 alternatives). Issue: servo torque margin unverified. Instructions: print, pan axis, tilt axis, wiring. Tests: pan sweep, tilt sweep.

## Friction log
Each item: what was ambiguous or awkward → what I did → suggested change to `docs/project-model.md` (not changed).

1. **Dependency walk across connections.** "Connections count as dependencies in both
   directions, transitively" makes every node of a connected product stale. In R3 the
   base, pan bracket and tilt servo form a chain, and the supply and MCU link both axes.
   → One-hop rule: a component reached across a connection is affected, and its dependent
   edges are followed, but its other connections are not crossed. → This is too
   conservative for **force or geometry transmission chains**. In R1, changing the board's
   hole pattern marks the screws but not the inserts or base bosses (board → screw →
   insert → boss). Suggest that packs declare propagation per port type or connection
   type (for example "transmits geometry" for fasteners, "transmits load" for couplings),
   and that the walk crosses those transitively. Make it an ADR.
2. **Fields versus edges.** The task gives `Instruction.references`, `Test.verifies` and
   `Artefact.inputs` as node data, and also has `references`, `verifies` and
   `generated_from` edge types. → Edges only for the first two. `Artefact.inputs`
   (node → version) is kept, but nothing checks it against the `generated_from` edges.
   → Suggest dropping `references`/`verifies` from the node descriptions and giving
   provenance one home, either version-stamped `generated_from` edges or `inputs`, not both.
3. **Common fields differ** between `project-model.md` (`kind` on every node, `created_in`,
   `updated_in`) and the task (neither). → Followed the task. → Decide. `created_in` and
   `updated_in` could be set by `apply_change_set`, but then `UpdateNode` is not a "full
   replacement". `kind` only belongs on Component and Process.
4. **`has_port` edge** is in `project-model.md` but not in the task. Ports are embedded in
   components, so it would be redundant. → Omitted. → Remove it from the spec.
5. **`connects` edge versus Connection node.** There are two ways to link components.
   → `connects` is a port-less logical link between components or subsystems and does
   not carry dependency. → Either remove it or define it as "a link before ports are
   modelled".
6. **No edge for "made by".** A Process says how a component is made, but no edge type
   fits. → `prc --depends_on--> cmp`. → Add `made_by` (component → process) and decide its
   dependency direction. A printer or nozzle change should arguably mark parts stale too
   (clearances).
7. **pint treats angles as dimensionless.** `Angle` would otherwise accept `percent`, and
   `AngularVelocity` would equal `Frequency`. → `Dimension.angular` requires the unit to
   reduce to radians, using pint's private `Unit._units` (no public accessor). → Keep, but
   note: `Torque` also accepts joules (same dimensionality), and `Temperature` accepts
   absolute (degC) and delta units alike. Spec should say whether energy/torque must be
   distinguished.
8. **Quantity equality is representational:** `1 mm != 0.001 m` as model fields. That is
   needed for exact round trips, but rules must compare through `to_pint()`. → Documented
   in the fixture rules. → Spec note: "compare quantities through pint, never with `==`".
9. **Parameter name appears twice** (dict key and `name` field). → A validator rejects a
   mismatch. → Use a list, or drop `name` from `Parameter`.
10. **`frozen=True` is shallow.** Lists and dicts inside nodes are still mutable, and
    versions share node objects. The purity test passes, but only by discipline.
    → Suggest tuples and read-only mappings for v1. JSON Schema is unchanged (arrays and
    objects).
11. **Pairwise compatibility rules are too narrow for some checks.** `(port_a, port_b)`
    has no connection or component context, rules must handle both port orders, and
    checks across many connections (supply current budget, I2C address conflicts, one
    servo per pocket) cannot be written as pair rules. → Rules are called for every
    connection and ignore pairs they are not about. → Register rules by port-type pair,
    and add the model-level "validators" from `pack-interface.md` to the registry.
12. **Whole-version validation on apply.** An error already in a version blocks every later
    change set unless that change set fixes all existing errors. → Kept whole-version. →
    Decide between "no errors after" (current) and "no new errors".
13. **Schema errors versus findings.** A bad ID prefix, a wrong dimension in a typed field
    or a bad parameter key raises Pydantic `ValidationError` at construction, before any
    change set exists. Registry-level problems are findings. → The change pipeline (API/AI)
    must turn `ValidationError` into findings. → State this layering in the spec.
14. **Port domain is stored twice** (on the port and on its registered type). → A mismatch is
    a finding. → Derive it from the registry, or keep it only for registry-less reading.
15. **`connection_type` is a free string**, not registered or checked. → Left free. →
    Register connection types, or derive them from the port-type pair.
16. **Ports are not nodes.** Edges, tests and `Finding.node_ids` cannot name a port, so
    port findings point at the owning component. → Spec should say whether a test may
    verify a port, or whether findings get a `port_ids` field.
17. **Requirements have no subject.** A target and comparison exist, but nothing links the
    quantity to the parameter it constrains, and ranges (4.8-6 V) are not expressible.
    → Text plus one target. → Add `subject` (node ID + parameter name) and range targets.
18. **Ports may sit in several connections** (supply 5 V feeds 3 inputs; a screw thread is in
    2 connections). The spec is silent. → Allowed. → Add `max_connections` to port types.
19. **`describe` cannot show values in one line.** It shows that `parameters` changed, not
    0.25 → 0.4 N·m. → Field names only. → A structured diff for the review UI.
20. **Change-set status** (proposed, rejected, applied) is in the spec, not in the task.
    → Omitted. It belongs with persistence.

## R2 and R4: likely misfits
- **R2 data logger.** I2C and SPI are buses: one MCU port, many sensors, address conflicts.
  Pairwise connections plus pair rules cannot check a bus (friction #11). There are no
  aliases for Pressure, Energy or Charge (battery mAh, Wh), and none for storage size
  (pint's `[information]`). Humidity is a plain ratio. Dashboard and firmware data flow
  fits the existing `data` ports.
- **R4 linear slider.** Motion passes through a transmission chain (stepper → pulley →
  belt → carriage). The one-hop walk loses changes along it (friction #1). Pitch
  (mm/rev), LinearVelocity and Acceleration aliases are missing. Constraints linking
  parameters (steps per mm = steps/rev x microsteps / (teeth x pitch)) are text-only in
  v0. Driver current versus motor current fits a pair rule; end stops fit ports.
- Both fit the node and edge vocabulary without changes to core entity types.

## Deviations from the task
- `Instruction` and `Test` have no `references`/`verifies` fields. Those relations are
  edges (decision 2, friction #2).
- `PackRegistry.register_process_kind` is added beyond section 4 (decision 7).
- Base branch is `task/0001-foundations`, not `main` (decision 1).

## Tool and dependency versions
- Runtime: `pint` 0.26.2 (pulls in `platformdirs` 4.14.9).
- Dev: `httpx2` 2.18.1 (pulls in `httpcore2` 2.18.1, `truststore` 0.10.5). Replaces `httpx` 0.29.0
  (and `httpcore`, `certifi`). Starlette 1.10.0 TestClient works with it.
- Unchanged: Pydantic 2.14.4, mypy 2.4.1, Ruff 0.17.6, pytest 9.2.0.

## Open issues and questions for the thinker
1. Dependency-walk semantics across connections (friction #1): accept the one-hop rule
   for now, or define pack-declared propagation before R4?
2. Relations as edges versus fields, and the single home for artefact provenance
   (friction #2).
3. Should a pack rule that raises be turned into a finding (`pack.rule_failed`) instead of
   propagating? Today only spec-valid ports reach rules, but a buggy rule still crashes
   `apply_change_set`.
4. `created_in`/`updated_in` and change-set status: add with persistence (TASK for Phase 1)?
5. Whole-version versus "no new errors" validation on apply (friction #12).
6. Should shallow immutability be fixed (tuples / read-only mappings) before the schema
   freezes as v1?
