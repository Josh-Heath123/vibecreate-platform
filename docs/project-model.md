# Project model

Status: draft v0. Will be refined by the model-kernel spike (TASK-0002) and frozen as v1
at the end of Phase 1. Changes to core entity types require an ADR.

The project model is a typed engineering graph that is independent of product category.
Packs extend it by registering component kinds, port types, parameters and validators.

## Core entity types

| Entity | Meaning |
| --- | --- |
| Requirement | A measurable need, with units and an acceptance test |
| Function | What the product must do, independent of how |
| Subsystem | A grouping of components that realises functions |
| Component | Anything that becomes a physical or software part. Its `kind` is registered by a pack (printed_part, purchased_part, mcu_board, firmware_module, web_app ...) |
| Port | A typed connection point on a component (mechanical, electrical, data). Its `port_type` is registered by a pack |
| Connection | A typed link between two compatible ports |
| Parameter | A named quantity with units (pint), owned by a node, possibly derived |
| Constraint | A rule linking parameters (for example torque margin >= 2) |
| Artefact | A generated file with provenance (inputs and their versions) |
| Process | How a component is made or obtained (fdm_print, purchase, laser_cut ...) |
| Instruction | An ordered build-guide step referencing components and tools |
| Test | A check that verifies a requirement, connection or artefact |
| Decision | Recorded rationale, with alternatives considered |
| Issue | An open risk or unresolved question |

## Common fields

Every node has: `id` (stable, prefixed by type, e.g. `cmp_...`), `type`, `kind` (for
pack-extensible types), `name`, `description`, `parameters`, `status`, `created_in`
(version), `updated_in` (version), and `source` (user, ai, pack).

## Edges

Typed, directed relations: satisfies, realises, part_of, has_port, connects,
derived_from, generated_from, verifies, references, depends_on. The dependency walk
follows edges marked as dependency-bearing to find stale nodes after a change.

## Versions and change sets

- A project has a linear list of versions. Each applied change set creates a version.
- A change set is a list of operations (add_node, update_node, remove_node, add_edge,
  remove_edge), each with a reason. It has an author (user or ai) and a status
  (proposed, rejected, applied).
- Applying a change set: schema validation, then pack validators, then a diff shown to
  the user, then apply on approval. Undo creates a new version that reverses the change.

## Units

All physical quantities are stored as value + unit and validated with pint. No bare
floats for lengths, voltages, currents, forces, torques, masses or temperatures.

## Example: R3 pan-tilt (sketch)

- Function `fn_pan`: rotate payload about vertical axis, range 180 deg, 1 s.
- Component `cmp_servo_pan` (kind purchased_part / servo) with ports: `horn`
  (mechanical, spline_25t), `signal` (electrical, pwm_input), `power` (electrical,
  power_in 4.8-6 V).
- Component `cmp_base` (kind printed_part) with port `servo_pocket` (mechanical).
- Connection `cmp_base.servo_pocket` <-> `cmp_servo_pan.body`.
- Connection `cmp_mcu.gpio_18` <-> `cmp_servo_pan.signal`.
