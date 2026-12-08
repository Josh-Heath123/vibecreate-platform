# Glossary

- **Artefact**: a generated file (STEP, 3MF, wiring SVG, firmware binary) with provenance.
- **Boundary propagation**: the default for a connection or net type. In the change-impact walk, the
  components on the other side are marked affected, but the walk does not continue past them
  (except along dependency edges).
- **Capability pack**: a plug-in package adding one discipline or process.
- **Change set**: a proposed list of model edits, validated and shown as a diff before applying.
- **Component**: any physical or software part in a project.
- **Connection**: a typed link between two ports. Its `connection_type` is registered by a pack.
- **Coupled propagation**: a connection or net type registered as `coupled` on named port properties
  (for example a fastened joint on `thread`). When one of those properties changes on one side, the
  components on the other side count as changed too, and the walk continues across their own links.
- **Core**: the domain-agnostic part of the back end.
- **Function**: something the product must do, independent of the solution.
- **Net**: a typed link between two or more ports, such as an I2C bus, a power rail or a shared
  shaft. Its `net_type` is registered by a pack, and a port belongs to at most one net.
- **Port**: a typed connection point on a component.
- **`produces`**: the edge from a Process to the Component it makes or obtains. The process depends
  on the component, so it becomes stale when the component changes.
- **Printer profile**: user data describing a printer (build volume, nozzle, materials, measured clearances).
- **Reference products**: R1 to R4, the validation set (see vision.md).
- **Solution pattern**: a pack-provided way to realise a function.
- **Thinker / worker**: the planning chat and Claude Code respectively.
