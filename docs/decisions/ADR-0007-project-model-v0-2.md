# ADR-0007: Project model v0.2

Status: accepted (2026-12-08). Supersedes parts of ADR-0004 where they conflict.

## Context
TASK-0002 built the v0 model kernel and expressed R1 and R3 through change sets. Its
friction log listed 20 issues and 6 open questions. R2 (I2C bus, power budget) and R4
(transmission chain) exposed gaps: multi-port links, more units, and a dependency walk
that either stops too early (one hop) or floods the graph (fully transitive).

## Decisions
1. **Change impact.** Dependency edges are followed transitively. Connections and nets
   are boundaries by default. A pack can declare a connection or net type `coupled` on
   named port properties; the walk crosses it only when one of those properties changed.
2. **Relations live in edges only.** `Artefact.inputs`, `Instruction.references` and
   `Test.verifies` fields are removed. Provenance is `input_version` on `generated_from`.
3. **Pack failures are findings.** A crashing rule becomes `pack.rule_failed` (error,
   names the pack). Strict mode re-raises in tests.
4. **Only new errors block.** A change set is rejected if it introduces an error finding
   absent from the previous version. Warnings never block. Identity:
   `(code, node_ids, port_ids)`.
5. **New Net node** for links among more than two ports.
6. **Port domain** is derived from the registered port type, not stored on the port.
7. **Connection types are registered**, with domains and propagation.
8. **Edges:** remove `has_port`; rename `connects` to `interfaces_with`; add `produces`
   (Process -> Component). Source depends on target.
9. **Versions stamped by apply.** `created_in`/`updated_in` are set by
   `apply_change_set`. `kind` exists only on Component and Process.
10. **Deep immutability** with tuples and a read-only mapping type.
11. **Parameter has no name field.** The mapping key is the name.
12. **Requirements** get a subject and a value-or-range target and are evaluated as
    warnings.
13. **Findings** gain `port_ids`. Ports stay embedded in components.
14. **Structured diff** with values; `describe` renders it.
15. **Schema errors** become `schema.invalid` findings through `parse_change_set`.
16. **Scoped registrar** per pack; duplicate names are errors.
17. **Units:** add Area, Volume, Density, Pressure, Energy, Charge, Resistance,
    Capacitance, LinearVelocity, Acceleration, TemperatureDelta, Information, DataRate.

## Deferred
- Constraint expressions and derived-parameter evaluation (needs its own design).
- Change-set status, approval, undo, optimistic concurrency: persistence task.
- Ports as first-class nodes: revisit only if findings with `port_ids` prove insufficient.

## Consequences
- Fixtures and tests from TASK-0002 must be migrated; no stored data exists yet, so no
  data migration is needed.
- Packs must think about propagation when registering connection and net types. Default
  `boundary` is safe: it under-reports staleness across links rather than flooding.
- R4 should need no core change after this ADR. That remains the generality gate.
