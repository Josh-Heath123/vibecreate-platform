# TASK-0003: Project model v0.2 revisions
Phase: 0 (spike A follow-up, production code)   Depends on: TASK-0002   Size: L

## Objective
Revise the model kernel to the v0.2 specification so it handles change impact across
physical links, multi-port nets, richer requirements and more units, and so a crashing
pack rule or a pre-existing error never blocks work. Prove it with R1, R3 and a new R2
fixture, plus a small transmission-chain test. All decisions are already made (ADR-0007):
implement them, do not redesign. If something in the spec does not work, stop and record
it in the report rather than inventing an alternative.

## Context
- Read first: `docs/project-model.md` (v0.2, the specification), `docs/pack-interface.md`
  (v0.2), `docs/decisions/ADR-0007-project-model-v0-2.md`, the TASK-0002 report.
- Inspect the existing code in `backend/src/vibecreate/core/` and `backend/tests/` before
  changing it. Pure in-memory library; no database, API, AI or front-end work.
- Suggested commit order below. One commit per numbered section is fine.

## Requirements

### 1. Immutability and fields
1. Add a core read-only mapping type (in `core/model/`) usable as a Pydantic field: it
   validates from a dict, serialises to a JSON object, is hashable, and raises on any
   mutation attempt. Replace every `dict` and `list` field in `core.model` with it or with
   tuples. JSON Schema output must still be plain `object` / `array`.
2. Remove `Parameter.name`. Remove `kind` from every node type except Component and
   Process. Add `created_in: int` and `updated_in: int` to all nodes; `apply_change_set`
   stamps them (AddNode: both = new version; UpdateNode: keep `created_in` from the old
   node, `updated_in` = new version) and ignores incoming values.
3. Remove `Port.domain`; derive it from the registry wherever it was used.
4. `Finding` gains `port_ids: tuple[str, ...] = ()`. Port-level findings must fill it.

### 2. Edges
1. Remove `has_port`. Rename `connects` to `interfaces_with` (non-dependency).
2. Add `produces` (Process -> Component, dependency-carrying). Migrate fixtures from
   `prc depends_on cmp` to `produces`.
3. Remove `Artefact.inputs`, `Instruction.references`, `Test.verifies` (and any similar
   relation fields you find; list them in the report). Add `input_version: int | None` to
   `Edge`: required on `generated_from`, rejected on every other edge type (finding codes
   of your choice, listed in the report).
4. Add `is_artefact_stale(version, artefact_id) -> bool` per the spec.

### 3. Registry
1. `PackRegistry.for_pack(name) -> PackRegistrar` as described in `docs/pack-interface.md`.
   Keep the existing registration functions working only if that is simpler than updating
   callers; there are no real packs yet, so updating callers is fine.
2. Duplicate registration of any name raises `RegistryError` at registration time.
3. `connection_type(...)` and `net_type(...)` per the spec. `max_connections` on port types.
4. Compatibility rules keyed by unordered port-type pair, called with a frozen
   `ConnectionContext`. Model-level `validator(name, fn)`.
5. Rule or validator exceptions become `pack.rule_failed` (error) with pack and rule name
   in the message. `PackRegistry(strict=True)` re-raises. All test fixtures use strict.

### 4. Net node
1. `Net` node (`net_` prefix): `net_type`, `members: tuple[port_id, ...]` (at least 2).
2. Validation: net type registered; each member port exists and its port type is allowed;
   a port is in at most one net; then the net type's validator with a `NetContext`.
3. `max_connections` counts Connections only, not net membership.

### 5. Requirements
1. `subject` (node id + parameter name, or node id + port id + property name) and `target`
   (Quantity with comparison, or Range with optional min/max).
2. Validation: missing subject node is an error; missing parameter/property is
   `requirement.unevaluable` (info); dimension mismatch is an error; unmet target is
   `requirement.unmet` (warning). Compare magnitudes through pint.

### 6. Change sets and validation
1. `parse_change_set(data: object) -> ChangeSet | list[Finding]`: Pydantic errors become
   `schema.invalid` findings whose message includes the error location.
2. `apply_change_set` rejects only for new error findings (identity in the spec). The
   result exposes `findings` (all, on the new version), `new_errors`, and
   `pre_existing_errors`. Test: a version with a known error (built with a lenient helper,
   or by registering a stricter rule after the fact) can still accept an unrelated change.
3. `diff(before, after) -> VersionDiff` with added/removed/changed nodes and edges and
   per-field, per-parameter, per-port-property before/after values. Ignore
   `created_in`/`updated_in`. `describe` uses it and shows values, e.g.
   `~ cmp_board.prt_hole_1.thread: M2.5 -> M3`.

### 7. Change impact
1. `NodeChange(node_id, changed_properties: frozenset[str] = frozenset())`.
2. `changes_between(before, after) -> list[NodeChange]`: one entry per added, removed or
   changed node; `changed_properties` is the union of port property names whose value
   differs (ports matched by id).
3. `affected_by(version, changes)` per the spec algorithm. Plain ids still accepted.
4. Keep the TASK-0002 R3 test passing unchanged in its expected set (plain ids = no
   coupling). If it cannot pass, stop and report why before changing the expectation.

### 8. Units
Add the aliases listed in the spec. Keep the angle check in one function with a test that
fails loudly if a pint upgrade changes its behaviour. Torque accepting joules is a known
limitation: test and document it, do not work around it. TemperatureDelta must reject
`degC` (offset unit) and accept `delta_degC` and `kelvin`.

### 9. Fixtures
1. Migrate R1 and R3 to v0.2. In the fixture pack, register `mechanical.fastened` (coupled
   on `thread`) and a press-fit type (coupled on `outer_diameter`); others boundary.
2. New `r2_data_logger.py`, through change sets only: MCU board, temperature/humidity
   sensor, RTC and small display on one I2C bus Net (addresses as port properties), SD card
   on SPI, USB 5 V supply and a 3.3 V regulator with power-rail Nets, firmware module, web
   dashboard app, printed enclosure (base, lid), requirements (logging interval, battery-free
   USB power, enclosure fits printer), functions, 3 instructions, 1 test.
3. Fixture net validators: duplicate I2C address on a bus (error, naming both ports);
   supply current budget exceeded on a power rail (error). Tests show each one firing.
4. Small transmission-chain test (not a full R4): motor shaft -> pulley (coupled on `bore`)
   -> belt (coupled on `pitch`) -> pulley -> carriage. Changing the belt pitch marks both
   pulleys as changed and the motor and carriage as affected only.
5. R1 test: changing the board's mounting-hole `thread` affects screws, inserts and the
   printed base, and the base's own other connections are not crossed.

## Constraints
- No new dependencies.
- Everything stays in `vibecreate.core` plus tests. `just boundaries` must pass.
- mypy strict; `type: ignore` only for missing third-party stubs, each with a comment.
- No product-specific names under `src/vibecreate/core/` (grep in report).
- Update `docs/glossary.md` for Net, coupled/boundary propagation and `produces`.
  Do not edit `docs/project-model.md`; propose changes in the report.

## Acceptance criteria
- [ ] `just check` passes, warnings as errors.
- [ ] R1, R2 and R3 build from empty through change sets with zero errors; JSON
      round-trip equality and JSON Schema generation succeed for all three.
- [ ] Mutating any nested mapping or sequence on a loaded model raises (test).
- [ ] Rejection tests: unregistered connection type, wrong connection domain,
      `max_connections` exceeded, port in two nets, non-member port type in a net,
      `input_version` missing on `generated_from`, requirement dimension mismatch,
      duplicate registration.
- [ ] `pack.rule_failed` test (non-strict) and re-raise test (strict).
- [ ] New-errors-only test as in 6.2.
- [ ] Impact tests: R1 thread change, transmission chain, unchanged R3 expectation,
      artefact staleness after an input update.
- [ ] `describe` output for one R2 change set with value changes included in the report.

## Report: extra sections required
1. Node, edge, connection and net counts for R1, R2, R3.
2. Friction log for v0.2 (same format as TASK-0002), especially anything awkward about
   coupled propagation or nets.
3. What R4 (motorised linear automation) would still need from core, if anything.

## Out of scope
Persistence, change-set status and approval, API endpoints, AI calls, real packs under
`packs/`, constraint and derived-parameter evaluation, front end.
