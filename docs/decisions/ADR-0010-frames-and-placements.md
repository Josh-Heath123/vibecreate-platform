# ADR-0010: Coordinate frames and placements

Status: proposed (2026-12-10). Design only; implemented in a later task, before any
multi-part assembly CAD (R3, R4). Answers TASK-0004 open question 3 (friction 4).

## Context
TASK-0004 placed R1's mounting holes, display window and buttons as separate Length
parameters (x, y) on ports and components, with the frame implied by the generator. That
works for one board in one box. It breaks as soon as parts are assembled: R3's pan servo
sits on a bracket that rotates on the base, R4's carriage moves along a rail. Generators,
validators (clearance, interference) and assembly guides all need one agreed way to say
where a part is and which way it faces.

## Decision
1. **One convention.** Right-handed frames, Z up. Every product has a world frame. All
   positions are Length quantities and all rotations Angle quantities, converted to
   millimetres and degrees only at a generator's job boundary.
2. **Every component has a local frame.** Its origin and axes are defined by its kind and
   documented by the pack that registers the kind (for example, a board: origin at a
   bottom corner of the board outline, Z normal to the component side). Generators build
   geometry in the local frame.
3. **New Parameter value type `Placement`**: `position` (three Length) and `rotation`
   (three Angle, intrinsic X then Y then Z). The implementation task must confirm the
   rotation order matches build123d's `Location` default with a test in the CAD image, and
   change this ADR if it does not. Property specs gain kind `placement`.
4. **Placing parts: a `placed_in` edge plus a `placement` parameter.** A Component or
   Subsystem may have at most one `placed_in` edge to a Subsystem (its physical parent
   assembly) and then a `placement` parameter giving its local frame relative to the
   parent's frame. No `placed_in` edge means placed in the world frame. The edge says
   *which* parent (a relationship, ADR-0007 decision 2); the parameter says *where* (the
   node's own property), so moving a part stamps the part and makes artefacts that read it
   stale through the existing mechanism. `placed_in` is dependency-carrying (child depends
   on parent) and must be acyclic.
5. **Ports may have a `placement` property** in their component's frame (for example a
   mounting hole's position and axis). This replaces loose x/y Length pairs for new kinds;
   existing R1 properties migrate in the implementation task.
6. **Core helpers, no geometry kernel.** Core gets pure functions to compose placements
   and to compute a node's or port's world placement by walking `placed_in`. Core never
   imports build123d; the maths is small and is unit-tested against known cases.
7. **Motion is out of scope here.** Joints, travel ranges and mates (placements derived
   from connections) come later. A moving axis is modelled for now as a placement plus a
   range-valued parameter (ADR-0011) for its travel.

## Alternatives considered
- **Placement stored on the `part_of` edge.** Rejected: `part_of` is a functional grouping
  and a component may belong to several; an edge change also does not stamp a node, so
  assembly artefacts would not go stale.
- **Mate-based assembly (constraints between ports) now.** Rejected for now: it needs a
  solver and a design of its own. Explicit placements are enough for R3 and R4 and stay
  valid input to a solver later.
- **Quaternions or matrices in the model.** Rejected for storage: hard for people and for
  the AI to read and write. They can be used inside the helpers.

## Consequences
- The implementation task adds `Placement`, `placed_in`, world-placement helpers, migrates
  R1 positions, and documents each pack kind's local frame.
- Validators that need geometry (interference, clearance) get a world placement for any
  part without knowing CAD.
- Open for the implementation task: whether a Subsystem needs its own frame origin
  parameter, and how instruction steps refer to directions ("from the top").
