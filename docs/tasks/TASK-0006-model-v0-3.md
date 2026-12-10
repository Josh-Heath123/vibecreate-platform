# TASK-0006: Project model v0.3 (net roles, range values, edge updates, process specs)
Phase: 0 (follow-up to spikes B and C, production code)   Depends on: TASK-0005   Size: L

## Objective
Revise the model to v0.3 so the workarounds found in the CAD and firmware spikes become
first-class: typed roles on net members, range-valued parameters with commanded ranges on
ports, an `UpdateEdge` operation with a helper that follows links by edge type, and
parameter specs for process kinds. Migrate the `electronics` and `firmware` packs and the
fixtures to use them, and rename the firmware limits header. All decisions are made
(ADR-0009, ADR-0011, and the list under Context): implement them, do not redesign. If
something does not work as specified, stop and record it in the report rather than
inventing an alternative.

## Context
- Read first: ADR-0009 (net member roles), ADR-0011 (range values), ADR-0010 (frames,
  **proposed, not implemented in this task**: read it so nothing here contradicts it),
  ADR-0007, ADR-0008, `docs/project-model.md`, `docs/pack-interface.md`, the TASK-0004
  and TASK-0005 reports.
- Inspect the existing code before changing it, especially `core/model/`, `core/packs/`,
  `packs/electronics`, `packs/firmware`, `packs/fdm` and `backend/tests/fixtures/`.
- Thinker decisions on open questions, recorded here so the report can refer to them:
  - TASK-0005 Q3: typed net roles (ADR-0009). Q4: commanded range (ADR-0011).
    Q8: `limits.h` becomes `vc_limits.h`. Q6 (scratch tmpfs) and the PlatformIO smoke test
    are TASK-0007. Q5 (firmware image size) and Q7 (flash set) are deferred.
  - TASK-0004 Q1, Q2: answered (ADR-0008, `represents`, per-artefact inputs). Q3: ADR-0010
    (design only). Q4: process kinds get parameter specs (section 3). Q5: pack settings,
    TASK-0007. Q6: `UpdateEdge` and a link helper (section 4). Q7: CAD image slimming
    deferred to deployment. Q8: `just check` stays as it is; Docker tests run in CI and
    through `just test-docker`.
- Suggested commit order: the numbered sections. One commit per section is fine.

## Requirements

### 1. Net member roles (core, ADR-0009)
1. `NetRoleSpec(port_types=None, min_members=0, max_members=None)` and a `roles` argument
   on `net_type(...)`. Registration errors (`RegistryError`): role `port_types` not a
   subset of `member_port_types`; `min_members > max_members`.
2. `Net.members: tuple[NetMember, ...]` with `NetMember(port_id, role: str | None = None)`.
   Keep the existing rules (at least 2 members, each port exists, port in at most one net,
   port type allowed).
3. Role validation and finding codes exactly as ADR-0009 decision 3, run before the net
   type's validator. Each finding names the net and the port ids.
4. `NetContext.members_with_role(role)` and `NetContext.role_of(port_id)`.
5. `diff`/`describe` show member role changes per ADR-0009 decision 5.
6. Core tests use a fixture net type that is not electrical (for example a shared-shaft
   net with `driver` (max 1) and `driven` roles), proving core knows nothing of buses.

### 2. Range values and commanded ranges (core + packs, ADR-0011)
1. `QuantityRange` Parameter value, `range` property-spec kind with dimension,
   `parameter.range_invalid`, JSON round trip and JSON Schema generation.
2. Requirement evaluation against a range subject per ADR-0011 decision 3. Reuse the
   isolated angle check for Angle ranges.
3. `describe` renders ranges as `min..max`.
4. `packs/electronics`: the port type for a PWM/servo signal input declares an optional
   `command_range` property (range). Use whatever port type TASK-0005 gave the servo
   signal input; do not add a servo-specific type to core.
5. `packs/firmware`: the generator reads the clamp limits from the `command_range` of the
   port at the far end of each output pin's connection, not from requirement targets.
   Missing `command_range` where the template clamps: the read step's existing
   missing-input finding (error). If the firmware needs a start position, use the range
   midpoint and note it in the report.
6. R3 fixture: remove `rest_angle`; set `command_range` on both servo signal inputs; point
   the pan and tilt requirements' subjects at those properties. If `rest_angle` was used
   for anything besides the workaround, stop and report it.

### 3. Process kind parameter specs (core)
1. `process_kind(name, properties=...)` takes the same `PropertySpec` mapping as
   `component_kind`, validated by the same code path and finding codes.
2. `packs/fdm`: `fdm.print` declares its profile-id parameter as required. Test: an
   `fdm.print` process without it gives the error finding.

### 4. `UpdateEdge` and link helper (core)
1. Change-set operation `UpdateEdge`: identifies the edge the same way `RemoveEdge` does
   and fully replaces its non-identity fields (today `input_version`). Identity fields
   cannot change (that is remove + add). Same validation as `AddEdge`, same no-op rule as
   `UpdateNode` (`change.noop`, no stamp). `parse_change_set` accepts it; `diff` and
   `describe` show edge field changes, for example
   `~ art_base_stl -generated_from-> cmp_base.input_version: 4 -> 7`.
2. `run_generator` uses `UpdateEdge` where it now removes and re-adds `generated_from`
   edges. The regeneration and per-artefact staleness tests stay green unchanged.
3. Pure helper in `core.model` (name it to fit the existing API), for example
   `linked(version, node_id, edge_type, direction="out" | "in") -> tuple[Node, ...]`,
   deterministic order. Replace the ad-hoc edge loops in packs and `run_generator` where
   it fits; list each replacement in the report.

### 5. Electronics and firmware migration
1. `packs/electronics`: declare roles on its net types. I2C bus: `sda` and `scl`
   (choose min/max so a bus needs at least one of each; justify in the report). Use roles
   wherever a validator or generator now finds a member through a net parameter or by
   guessing (power rails included if they do); list each in the report. Remove the net
   parameters that hold port ids.
2. `packs/firmware` reads SDA/SCL pins through `NetContext`-style role lookup on the model
   (it must still not import `electronics`; role names are a convention, as port property
   names are).
3. R2 fixture migrated through change sets. Generated `pins.h` for R2 and R3 is
   byte-identical before and after this section (test or report the diff if not).
4. Rename the generated `include/limits.h` to `include/vc_limits.h`, update includes,
   and remove the `#include_next` trick. Test: no generated file in the firmware project
   uses `#include_next`, and no generated header shares a name with a standard C/C++ or
   Arduino header the toolchain ships (a fixed list in the test is fine).

### 6. Docs
Update `docs/project-model.md` (status v0.3; NetMember and roles; QuantityRange;
UpdateEdge; process kind specs; requirement evaluation on ranges),
`docs/pack-interface.md` (`net_type(..., roles=...)`, `process_kind(..., properties=...)`,
`range` spec kind, the link helper) and `docs/glossary.md` (net role, commanded range).
These edits are approved. Commit ADR-0009, ADR-0010 and ADR-0011 as supplied; do not
edit ADR-0010.

## Constraints
- No new dependencies. Core never imports packs; packs never import each other;
  `just boundaries` must pass.
- No product-specific names under `src/vibecreate/core/` (grep in report).
- mypy strict, warnings as errors. Fixtures built through change sets only; all tests use
  `PackRegistry(strict=True)`.
- Do not start ADR-0010 work (no `Placement`, no `placed_in`).

## Acceptance criteria
- [ ] `just check` passes; CI (including the Docker jobs) passes.
- [ ] R1, R2 and R3 build from empty with zero errors; JSON round trip and JSON Schema
      succeed for all three.
- [ ] Role tests: each of the five `net.role_*` codes fires on a fixture net type; both
      registration errors raise; R2 I2C bus with a missing `scl` member gives an error.
- [ ] Range tests: invalid range, dimension mismatch, Range target met and unmet,
      comparison target against a range subject (le uses max, ge uses min).
- [ ] Changing R3's pan `command_range` through a change set changes `vc_limits.h`,
      marks the firmware artefacts stale, and a host test proves the new clamp.
- [ ] Changing only R3's pan requirement target to exclude the `command_range` gives
      `requirement.unmet` and leaves the firmware source archive hash unchanged.
- [ ] `UpdateEdge` tests: field change, no-op, attempt to change identity rejected,
      invalid `input_version` rejected; `run_generator` uses it.
- [ ] Process-kind spec test (3.2).
- [ ] `just fw-r2` and `just fw-r3` still compile and pass host tests with no network.

## Report: extra sections required
1. Node, edge, connection and net counts for R1, R2, R3 (compare with TASK-0005).
2. Every net parameter, rest value or other workaround removed, and what replaced it.
3. `describe` output for one R2 change set that changes a member role and one R3 change
   set that changes a `command_range`.
4. Friction log for v0.3. Note anything in ADR-0010 that this task's code makes harder.

## Out of scope
ADR-0010 implementation (placements, frames), JobSpec scratch, the PlatformIO smoke test
and pack settings (TASK-0007), firmware and CAD image size, flash set, persistence, API,
AI calls, front end.
