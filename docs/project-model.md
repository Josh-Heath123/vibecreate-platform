# Project model

Status: draft v0.3 (implemented by TASK-0006: net member roles, range values, UpdateEdge,
process kind specs). Frozen as v1 at the end of Phase 1. Changes to core entity types
after v1 require an ADR. Decisions behind this version: ADR-0007, ADR-0009, ADR-0011.
ADR-0010 (frames and placements) is proposed and not implemented.

The project model is a typed engineering graph that is independent of product category.
Packs extend it by registering component kinds, process kinds, port types, connection
types, net types and validators. Core ships with an empty registry.

## Core entity types

| Entity (id prefix) | Meaning |
| --- | --- |
| Requirement (`req_`) | A measurable need: text, optional subject, optional target (value or range) |
| Function (`fn_`) | What the product must do, independent of how |
| Subsystem (`sub_`) | A grouping of components that realises functions |
| Component (`cmp_`) | Anything that becomes a physical or software part. `kind` is pack-registered |
| Port (`prt_`) | A typed connection point owned by a component. Not a node, but its id is globally unique and findings can name it |
| Connection (`con_`) | A typed link between exactly two ports. `connection_type` is pack-registered |
| Net (`net_`) | A typed link between two or more ports (bus, power rail, shared shaft). `net_type` is pack-registered. New in v0.2; member roles in v0.3 |
| Constraint (`cst_`) | A rule linking parameters. Text only until expression evaluation is designed |
| Artefact (`art_`) | A generated file. Provenance lives on its `generated_from` edges |
| Process (`prc_`) | How a component is made or obtained. `kind` is pack-registered |
| Instruction (`ins_`) | An ordered build-guide step. What it refers to is expressed with edges |
| Test (`tst_`) | A check. What it verifies is expressed with `verifies` edges |
| Decision (`dec_`) | Recorded rationale, with alternatives considered |
| Issue (`iss_`) | An open risk or unresolved question |

Parameter is a value owned by a node or a port, not a node.

## Common fields

Every node has: `id`, `type`, `name`, `description`, `parameters` (name -> Parameter),
`status` (proposed | auto_checked | approved | verified), `source` (user | ai | pack),
`created_in` and `updated_in` (version numbers).

- `kind` exists only on Component and Process. Connection has `connection_type`, Net has
  `net_type`, Port has `port_type`. All four are registered strings, never enums.
- `created_in` and `updated_in` are stamped by `apply_change_set`. Whatever an operation
  carries in those fields is overwritten. They are excluded from diffs and `describe`.
  An UpdateNode that changes nothing else is not stamped (see change sets).
- A Parameter has `value` (Quantity, QuantityRange, str, int, float or bool),
  `derived: bool` and an optional free-text `expression`. It has no `name`; the mapping
  key is the name.
- A **QuantityRange** (v0.3, ADR-0011) is `min..max`, both Quantities and both required,
  of the same dimension, with `min <= max` compared through pint. JSON:
  `{"min": {"value": .., "unit": ..}, "max": {...}}`. A range that breaks those rules
  still parses and is reported as `parameter.range_invalid` (error). Property specs have a
  `range` kind with a dimension, checked on both bounds. `describe` shows a range as
  `20 deg..160 deg`.
- Models are deeply immutable: sequences are tuples, mappings are a core read-only
  mapping type. JSON stays plain arrays and objects.

## Ports

A Port has `id`, `name`, `port_type` and `properties` (name -> Parameter). It has no
`domain` field: the domain (mechanical | electrical | data) comes from the registered
port type. A port type may set `max_connections`; net membership does not count toward it.
A port may belong to at most one Net.

## Connections and nets

- A Connection has `port_a`, `port_b`, `connection_type`. The registered connection type
  says which domains it may join, how changes propagate across it (below), and may carry
  validation rules.
- A Net has `net_type` and `members`: two or more `NetMember(port_id, role)`, JSON
  `{"port_id": "prt_...", "role": "sda"}` (`role` may be null). The registered net type
  says which port types may be members, which **roles** they may play, how changes
  propagate, and may carry a validator over all members (for example: duplicate bus
  addresses, supply current budget). `Net.port_ids`, `Net.ports_with_role(role)` and
  `Net.role_of(port_id)` answer membership questions without the registry.
- Roles (v0.3, ADR-0009): a net type declares a mapping of role name to
  `NetRoleSpec(port_types=None, min_members=0, max_members=None)`. Core checks roles
  before the net validator, which runs only when they pass: `net.role_missing` (the net
  type has roles, a member has none), `net.role_unknown`, `net.role_not_allowed` (a role
  on a net type without roles), `net.role_port_type`, `net.role_count` (outside
  `min_members..max_members`). All are errors naming the net and the port ids. Role names
  are local to the net type and mean nothing to core. A role change is a change of the Net
  node (stamped); `describe` shows it as `~ net_i2c.members[prt_mcu_21].role: scl -> sda`.
  Roles do not change propagation.
- Coupled property names are a pack convention: every port on a `coupled` connection or
  net should have each of its `coupled_properties`, under that same name (for example an
  insert body and the boss it presses into both use `outer_diameter`). A port that lacks
  one gets a `connection.coupled_property_missing` warning (for nets too), because a change
  on it could never cross the link.

## Edges

Typed, directed relations. Convention: **the source depends on the target.**

| Edge | Typical source -> target | Carries dependency |
| --- | --- | --- |
| satisfies | Function/Component/Subsystem -> Requirement | yes |
| realises | Component/Subsystem -> Function | yes |
| part_of | Component -> Subsystem, Subsystem -> Subsystem | no |
| interfaces_with | Subsystem/Function -> Subsystem/Function (concept level, before ports exist) | no |
| derived_from | any -> any | yes |
| generated_from | Artefact -> any; carries `input_version` | yes |
| represents | Artefact -> Component (the part a generated file is a model of) | no |
| produces | Process -> Component | yes |
| verifies | Test -> Requirement/Connection/Component/Artefact | yes |
| references | Instruction/Test/Decision/Issue -> any | yes |
| depends_on | any -> any (escape hatch; use a specific edge when one fits) | yes |

Removed in v0.2: `has_port` (ports are owned by their component) and `connects` (renamed
`interfaces_with`; physical links are Connections and Nets). The allowed node types for
each edge are kept in one table in code.

`generated_from` carries `input_version: int`, the version of the target node the
artefact was generated from. An artefact is stale when any target's `updated_in` is
greater than that edge's `input_version`.

`linked(version, node_id, edge_type, direction="out" | "in")` returns the nodes linked to
a node by one edge type, in ID order (pure; edges to missing nodes are skipped).

`represents` names the component an artefact is a model of (for example the STL of an
enclosure base). It carries no dependency: whether the artefact is stale comes only from
its `generated_from` edges. Added by TASK-0004.

## Requirements

- `subject` (optional): a node id plus either a parameter name, or a port id and
  property name. It says which value the requirement is about. The node must exist (a
  missing subject node or port is an error), so a requirement captured before its
  component gets its subject with an UpdateNode once the component exists.
- `target` (optional): either a Quantity with `comparison` (lt | le | eq | ge | gt), or a
  Range with optional `min` and `max` Quantities.
- A requirement with subject and target is evaluated during validation: unmet gives a
  `requirement.unmet` warning, a missing subject value gives `requirement.unevaluable`
  info. Dimension mismatch between target and subject value is an error.
- The subject may be a range-valued property (v0.3, ADR-0011), for example a port's
  commanded range. A Range target is met when the subject range lies inside it; a
  comparison target compares the subject's max for `lt`/`le`, its min for `gt`/`ge`, and
  `eq` needs min == max == target. An invalid subject range is `requirement.unevaluable`.

## Versions and change sets

- A project has a linear list of immutable versions. Each applied change set creates one.
- A change set is a list of operations (AddNode, UpdateNode with full replacement,
  RemoveNode, AddEdge, UpdateEdge, RemoveEdge), each with a reason, plus author and
  summary.
- UpdateEdge (v0.3) finds the edge by ID, like RemoveEdge, and replaces its non-identity
  fields (today `input_version`). Its `type`, `source` and `target` must stay the same
  (`change.edge_identity_changed`; that is a remove and an add). It is validated like
  AddEdge, an unchanged edge is a `change.noop`, and it stamps no node.
  `describe` shows `~ art_base_stl -generated_from-> cmp_base.input_version: 4 -> 7`.
- `parse_change_set(data)` turns raw input (for example from the AI) into a ChangeSet or
  `schema.invalid` findings. It never raises for bad input.
- Applying: apply operations, stamp versions, validate the whole new version, then compare
  with the findings of the previous version. **The change set is rejected only if it adds
  an error finding that was not already present.** Warnings never block. Pre-existing
  errors are reported but do not block, so a project with a known problem stays editable.
  Finding identity is `(code, sorted node_ids, sorted port_ids, rule)`. `rule` is set
  (as `"<pack>:<rule name>"`) on `pack.rule_failed`, so two different crashing rules are
  different findings.
- An UpdateNode equal to the current node, ignoring `created_in`/`updated_in`, or an
  UpdateEdge equal to the current edge, is a no-op: it is not stamped (so it marks no artefact stale) and gives a `change.noop`
  info finding. If every operation is a no-op, no new version is created.
- Change-set status (proposed | rejected | applied), approval and undo belong to the
  persistence layer, not to the in-memory model.
- `diff(before, after)` returns a structured diff with before/after values for fields,
  parameters, port properties, net members and their roles, and edge fields. `describe`
  renders it as text.

## Change impact (dependency walk)

`affected_by(version, changes, registry)` returns the nodes that may be stale; the
registry supplies the connection and net types. `impact(...)` returns the same walk split
into nodes that count as **changed** and nodes that are only **affected**. `changes` is a
list of `NodeChange(node_id, changed_properties, changed_ports)`: `changed_ports` maps port
ids to the names of their properties that changed, and `changed_properties` is their union.
`changes_between(before, after)` computes them (every property of an added or removed port
counts as changed). Plain node ids are accepted and mean "no port property changed".

1. Dependency edges: if X is changed or affected, every node whose dependency edge
   targets X is affected, transitively.
2. Connections and nets touching a changed node: the Connection/Net node and the
   components on the other side are affected. A changed Connection/Net node affects the
   components it links.
3. They are also treated as **changed** (so the walk continues across their connections)
   only if the connection or net type is `coupled` and one of its `coupled_properties`
   changed. The changed set carried forward is that intersection. Otherwise the
   connection is a boundary: the walk stops there except for dependency edges.
   Unregistered types are boundaries.
4. Coupling is per port where that is known: from a node whose change names
   `changed_ports`, only the properties of its ports on that connection or net count. A
   node reached through coupling (or given without `changed_ports`) counts as changed as
   a whole: its changed properties count on all its links.
5. Affected-only nodes never cross connections or nets.
6. Cycle-safe and pure.

Example: one of a board's mounting-hole threads changes; the screw in that hole (fastened,
coupled on `thread`) becomes changed, the other three screws are only affected; the
insert under that screw (fastened, coupled on `thread`) becomes changed; the printed base
(press-fit, coupled on `outer_diameter`) is affected but the walk stops there.

## Units

All physical quantities are value + unit, validated with pint. No bare floats for
physical values. Quantity `==` is representational (`1000 mm` != `1 m`); anything that
compares magnitudes (validators, requirement evaluation) compares through pint.

Dimension aliases: Length (also used for thread pitch and lead), Area, Volume, Angle,
Mass, Density, Force, Torque, Pressure, Energy, Power, Voltage, Current, Charge,
Resistance, Capacitance, Time, Frequency, AngularVelocity, LinearVelocity, Acceleration,
Temperature (absolute), TemperatureDelta, Information, DataRate.

Pitch and lead (thread pitch, belt pitch, screw lead) are entered as a Length per
revolution: a lead of 8 mm per turn is `8 mm`. `8 mm/turn` is rejected, because pint
gives it an inverse angle.

Known limits: pint treats angles and information (bits) as dimensionless, so the check
that tells them apart is a single isolated function; Torque also accepts joules (same
dimension). TemperatureDelta rejects offset units such as `degC`.
