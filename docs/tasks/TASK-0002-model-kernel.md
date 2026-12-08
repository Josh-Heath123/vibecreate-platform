# TASK-0002: Project model kernel (v0)
Phase: 0 (spike A, kept as production code)   Depends on: TASK-0001   Size: L

## Objective
Implement the first version of VibeCreate's domain-agnostic project model in
`vibecreate.core`: typed nodes and edges, ports with pack-registered types, quantities
with units, immutable project versions, change sets with validation, and the dependency
walk. Prove it is general by expressing two unrelated reference products, R1 (board
enclosure) and R3 (pan-tilt mechanism), using only test fixtures for product-specific
types. This is the most important design review of Phase 0: the report must show where
the model felt awkward.

## Context
- Read: `docs/project-model.md` (the specification for this task), `docs/pack-interface.md`,
  `docs/architecture.md` (dependency rules), ADR-0004, ADR-0006, `docs/vision.md` (R1, R3).
- Pure in-memory Python library. No database, API, AI or front-end work.

## Requirements

### 0. Housekeeping (separate commit first)
1. Replace the back-end dev dependency `httpx` with `httpx2` so Starlette's TestClient
   uses it and the deprecation warning disappears. Approved by the thinker.
2. Make pytest treat warnings as errors (`filterwarnings = ["error"]`) so new warnings
   fail CI. If a third-party warning cannot be fixed, ignore that one warning explicitly
   with a comment and list it in the report.

### 1. Quantities and units (`core/model/units.py`)
1. Add `pint` as a runtime dependency (approved). One shared `UnitRegistry`.
2. A Pydantic-compatible `Quantity` type that serialises to JSON as
   `{"value": <float>, "unit": "<pint unit string>"}` and validates on load.
3. Dimension-checked annotated aliases for at least: `Length`, `Angle`, `Mass`, `Force`,
   `Torque`, `Voltage`, `Current`, `Power`, `Time`, `Frequency`, `Temperature`,
   `AngularVelocity`. Assigning a value of the wrong dimension raises a validation error.
4. No bare floats for physical quantities anywhere in `core.model`.

### 2. Identifiers (`core/model/ids.py`)
Stable string IDs with a type prefix and random suffix, for example `req_…`, `fn_…`,
`sub_…`, `cmp_…`, `prt_…` (port), `con_…`, `edg_…`, `dec_…`, `iss_…`, `tst_…`, `ins_…`,
`art_…`, `prc_…`, `cs_…`. Use only the standard library (`uuid4` or `secrets`). Tests may
pass explicit IDs for readability.

### 3. Node and edge types (`core/model/nodes.py`, `core/model/edges.py`)
1. A common `Node` base with: `id`, `type`, `name`, `description`, `parameters`
   (name -> Parameter), `source` (user | ai | pack), `status` (proposed | auto_checked |
   approved | verified). Models are immutable (`frozen=True`).
2. `Parameter`: `name`, `value` (Quantity, string, number or bool), `derived: bool`,
   optional `expression` (free text for now, not evaluated).
3. Node types: Requirement (text, optional target Quantity, comparison), Function,
   Subsystem, Component (with `kind: str` and `ports: list[Port]`), Connection (port A
   id, port B id, `connection_type: str`), Constraint (text only in v0), Artefact (path,
   media type, `inputs: dict[node_id, version]`), Process (`kind: str`), Instruction
   (order, text, references), Test (text, verifies), Decision (choice, rationale,
   alternatives), Issue (text, severity).
4. `Port`: `id`, `name`, `port_type: str` (e.g. `electrical.pwm_input`), `domain`
   (mechanical | electrical | data), `properties: dict[str, Parameter]`.
5. `Edge`: `id`, `type`, `source`, `target`. Edge types: satisfies, realises, part_of,
   connects, derived_from, generated_from, verifies, references, depends_on. Each edge type
   declares whether it carries dependency (used by the dependency walk) and which node
   types it may link. Keep that table in one place in code.
6. `Component.kind`, `Process.kind` and `Port.port_type` are plain strings validated
   against the registry (section 4), never Python enums of product-specific values.

### 4. Registry (`core/packs/registry.py`)
1. `PackRegistry` with methods to register component kinds, port types (with domain and
   a JSON-schema-like dict or Pydantic model for required properties) and port
   compatibility rules (a function `(port_a, port_b) -> list[Finding]`).
2. A `Finding` type (`severity`: error | warning | info, `code`, `message`, `node_ids`)
   in `core/validation/findings.py`, used by every validator.
3. Nothing pack-specific in `core`. The registry ships empty.

### 5. Project and versions (`core/model/project.py`)
1. `ProjectVersion`: immutable snapshot with `project_id`, `version: int`, `nodes`,
   `edges`, `parent_version`, `change_set_id`.
2. `validate(version, registry) -> list[Finding]` checks: every edge references existing
   nodes; edge type allowed between those node types; every connection references
   existing ports; port types and component kinds are registered; port compatibility
   rules pass; no duplicate IDs.
3. JSON round-trip: `ProjectVersion.model_dump_json()` then load gives an equal object.
4. `ProjectVersion.model_json_schema()` works (we will generate TypeScript from it later).

### 6. Change sets (`core/model/changes.py`)
1. `ChangeSet`: `id`, `author` (user | ai | pack), `summary`, `operations`. Operations:
   `AddNode`, `UpdateNode` (full replacement of the node), `RemoveNode`, `AddEdge`,
   `RemoveEdge`, each with a `reason: str`.
2. `apply_change_set(version, change_set, registry) -> ApplyResult` is a pure function.
   On success it returns the new `ProjectVersion` (version + 1). On failure it returns
   the findings and no new version. Never mutates the input.
3. Removing a node that still has edges or connections is an error unless the same change
   set removes them.
4. `describe(change_set, before)`: a plain-text, human-readable diff (one line per
   operation, for example `+ Component cmp_servo_pan "Pan servo" (purchased_part.servo)`).

### 7. Dependency walk (`core/model/dependencies.py`)
`affected_by(version, changed_node_ids) -> set[str]`: follows dependency-carrying edges
(and connections, which count as dependencies in both directions) transitively and
returns every node that may be stale. Pure function, cycle-safe.

### 8. Reference fixtures (`backend/tests/fixtures/`)
1. `fixture_pack.py`: a test-only registration function that registers the component
   kinds, port types and compatibility rules R1 and R3 need, as a real pack would. This
   lives in tests, not in `packs/`, because pack content is out of scope for this task.
2. `r1_enclosure.py` and `r3_pan_tilt.py`: build each product **through change sets
   only**, starting from an empty version. Minimum content:
   - R1: requirements (internal clearance, wall thickness, fits printer build volume),
     functions (hold board, expose display, expose buttons), components (board as
     purchased part with mounting-hole port, display, 2 buttons, printed base, printed
     lid, 4 screws, 4 heat-set inserts), mechanical connections, a Process for each
     printed part, 3 instructions, 1 test.
   - R3: requirements (pan range 180 deg, tilt range 90 deg, payload 150 g, move in 1 s),
     functions (pan, tilt, control from browser), components (2 servos with horn, signal
     and power ports; MCU board; 5 V supply; printed base, pan bracket, tilt bracket;
     firmware module; web app), electrical connections (GPIO to servo signal, 5 V to
     servo power, ground), mechanical connections, a Decision (servos over steppers), an
     Issue (servo torque margin unverified).
3. Compatibility rules in the fixture pack must reject at least: connecting a PWM output
   to a power input; a 3.3 V logic output to a 5 V-only input when flagged; mismatched
   mechanical interface sizes (e.g. M3 screw into M4 insert).

## Constraints
- Only new runtime dependency: `pint`. Dev change: `httpx` -> `httpx2`. Nothing else.
- All code in `vibecreate.core` (no `packs/` content). `just boundaries` must still pass.
- mypy strict with no `type: ignore` except where a third-party stub is missing, each
  with a comment.
- Prefer clarity over cleverness; no metaclass magic. Public functions have docstrings.

## Acceptance criteria
- [ ] `just check` passes, with pytest warnings treated as errors.
- [ ] R1 and R3 build from empty through change sets and validate with zero errors.
- [ ] Round-trip JSON equality for both fixtures; JSON Schema generation succeeds.
- [ ] Invalid change sets are rejected with specific findings (tests for each): wrong
      unit dimension, unregistered port type, incompatible connection, dangling edge,
      removing a connected node, disallowed edge type between node types.
- [ ] `affected_by` on R3 when the pan servo changes returns at least: the pan bracket,
      the base, the MCU connection, the 5 V supply connection, the firmware module, and
      any instruction or test referencing the servo; and nothing from the tilt chain that
      does not depend on it. Exact expected set asserted in a test.
- [ ] `describe()` output for one R3 change set included in the report.
- [ ] No product-specific names anywhere under `src/vibecreate/core/` (grep in report).

## Testing requirements
Unit tests per module; property-style test that `apply_change_set` never mutates its
input; tests for each rejection path; fixture tests for R1 and R3.

## Report: extra sections required
1. Node, edge and connection counts for R1 and R3, and a short text outline of each.
2. **Friction log**: every place where the specification in `docs/project-model.md` was
   ambiguous, awkward, or forced a workaround, with your suggested change. Do not change
   the specification yourself; propose it.
3. Anything you think R2 (data logger) or R4 (linear automation) would not fit.

## Out of scope
Persistence, Alembic, API endpoints, AI calls, real packs under `packs/`, expression
evaluation for derived parameters, front end.
