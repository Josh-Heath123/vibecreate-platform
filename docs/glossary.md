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
  (for example a fastened joint on `thread`). When one of those properties changes on a port of the
  link, the components on the other side count as changed too, and the walk continues across their
  own links. Ports on a coupled link should all use the coupled property names (a pack convention).
- **Board file**: data describing an MCU board: its usable GPIO pins, each with its capabilities
  (`digital_out`, `pwm`, `adc`, `input_only`, `strapping`), and how firmware is built for it. A JSON
  file in the electronics pack's format; its ID is the file name. Its pins become `electrical.gpio`
  ports with those capabilities as port properties.
- **Core**: the domain-agnostic part of the back end.
- **Finding identity**: `(code, node IDs, port IDs, rule)`. A change set is rejected only for error
  findings whose identity was not already present on the previous version.
- **Firmware module**: a `firmware.module` component: the software on one MCU. The firmware
  generator reads what it drives from the model (the MCU it `depends_on`, what is wired to the
  MCU's GPIO ports, the requirements on those parts) and builds a PlatformIO project from templates.
- **Function**: something the product must do, independent of the solution.
- **Generator**: pack code that turns part of the model into files: `read` the model, run a sandboxed
  `job`, and say which output files become `artefacts`. Run with `run_generator`, which returns a
  change set.
- **No-op update**: an UpdateNode that changes nothing but the version stamps. It is skipped with a
  `change.noop` info finding and marks nothing stale.
- **Net**: a typed link between two or more ports, such as an I2C bus, a power rail or a shared
  shaft. Its `net_type` is registered by a pack, and a port belongs to at most one net.
- **Port**: a typed connection point on a component.
- **`produces`**: the edge from a Process to the Component it makes or obtains. The process depends
  on the component, so it becomes stale when the component changes.
- **Printer profile**: user data describing a printer (build volume, nozzle, materials, measured clearances).
  A JSON file in the fdm pack's format; its ID is the file name, and an `fdm.print` process chooses
  one with its `printer_profile` parameter.
- **Reference products**: R1 to R4, the validation set (see vision.md).
- **Sandbox job**: a command run in a container with no network, a non-root user, a read-only root
  filesystem and hard limits (`core.jobs`). CAD and firmware builds only ever run as sandbox jobs.
- **Solution pattern**: a pack-provided way to realise a function.
- **Thinker / worker**: the planning chat and Claude Code respectively.
