# Capability pack interface

Status: draft v0.5 (TASK-0006: net roles, range specs, process kind specs, `linked`).
Finalised in Phase 1. Decisions: ADR-0006, ADR-0007, ADR-0008, ADR-0009, ADR-0011.

A capability pack is a Python package under `src/vibecreate/packs/<name>/` that
registers its capabilities through one function:

```python
def register(registrar: PackRegistrar) -> None: ...
```

A pack may take extra keyword arguments with defaults for user configuration; the fdm pack
takes `profiles` (its printer profiles, loaded from JSON files) and the electronics pack
`boards` (its board files).

`PackRegistrar` is obtained with `registry.for_pack("<name>")`. Every registration it
makes is stamped with the pack name, so findings and errors can name the pack.
Registering a name that already exists is an error at registration time.

## Model registrations (implemented)

| Call | Registers |
| --- | --- |
| `component_kind(name, properties=...)` | A component kind with a property spec |
| `process_kind(name, properties=..., description="")` | A process kind with a property spec for its parameters, checked like a component kind's (`process.missing_value`, `process.value_type`, `process.value_dimension`, `process.unknown_value`) |
| `port_type(name, domain, properties=..., max_connections=None)` | A port type. Domain lives here, not on ports |
| `connection_type(name, domains, propagation="boundary" or "coupled", coupled_properties=())` | A connection type |
| `net_type(name, member_port_types, propagation=..., coupled_properties=(), validator=None, roles=None)` | A net type, the roles its members play (`NetRoleSpec`) and an optional validator over all members |
| `compatibility_rule(port_type_a, port_type_b, rule)` | A rule for an unordered pair of port types |
| `validator(name, fn)` | A whole-model validator: `fn(version, ctx) -> list[Finding]` |
| `generator(name, spec)` | A generator (below), found by core by name |

Rules receive a read-only context (`ConnectionContext`: the connection, both components,
both ports and their specs, the version; `NetContext` similarly for nets). Rules only run
on ports that already passed their property spec.

A `PropertySpec` has a `kind`: `quantity` or `range` (both need a `dimension`),
`string`, `number` or `boolean`. A `range` value is a `QuantityRange` (`min..max`).

**Net roles** (ADR-0009): `roles` maps a role name, local to the net type, to
`NetRoleSpec(port_types=None, min_members=0, max_members=None)`. A role's `port_types`
must be member port types, and `min_members <= max_members`, or registration raises
`RegistryError`. Core checks every member's role and the counts before the net validator
runs, so a validator sees valid roles: `ctx.members_with_role(role)` returns the members
(each a `NetPort` with `port`, `component`, `spec` and `role`), `ctx.role_of(port_id)` a
member's role. Store relationships as roles, never as net parameters holding port IDs.

**Following edges**: `linked(version, node_id, edge_type, direction="out" | "in")` (in
`core.model.project`) returns the linked nodes in ID order. Use it instead of looping over
`version.edges`.

## Generators (implemented, TASK-0004)

A `GeneratorSpec` (`core/packs/generators.py`) has three pure parts:

| Part | Signature | Does |
| --- | --- | --- |
| `read` | `(version, target_id) -> GeneratorInputs[T] \| list[Finding]` | Collects the inputs from the model, plus the IDs of every node it read. Findings for anything missing |
| `job` | `(inputs) -> JobSpec` | The sandbox job: image, command, input files, limits |
| `artefacts` | `(inputs, result) -> list[ArtefactDraft] \| list[Finding]` | Which output files become Artefact nodes: file, media type, the component each represents, the nodes each was made from (`inputs`), and values to record. Or findings, when the job ran to completion but reports that its work failed (a compile error, failing tests) |

`artefacts` gets the inputs as well as the job result, so which node a file belongs to
comes from the model, never from the sandboxed job's output.

`run_generator(version, registry, name, target_id, runner, store)` (`core/packs/generate.py`)
reads, runs the job through a `JobRunner`, stores every artefact file in an
`ArtefactStore` (content-addressed: `<sha256>.<ext>`) and returns **one change set** that
adds or updates an Artefact node per draft, with a `represents` edge to the component
the file is a model of and a `generated_from` edge carrying `input_version` to every node
the file was made from. A draft's `inputs` name those nodes: a subset of what `read`
returned (anything else is `generator.bad_draft`), or `None` for all of it. Declaring
inputs per file keeps one part's files fresh when only another part changes. On a rerun
an existing `generated_from` edge whose input changed gets an `UpdateEdge` with the new
`input_version`. It never applies the change set. Failures are
findings (`generator.*`, `pack.rule_failed` for a generator part that raised, or the
generator's own findings from `artefacts`).

### Job outcome versus job failure (ADR-0008)

A job exits 0 when it ran to completion, even if its work failed, and reports the outcome
in its own output (the firmware job writes `result.json`). The generator's `artefacts`
part reads that outcome and returns findings in the pack's terms (for example
`firmware.build_failed` with a log excerpt) instead of drafts. If it returns any finding,
`run_generator` returns those findings, stores nothing and builds no change set. A
non-zero exit, a timeout or rejected output mean the job itself could not run:
`generator.job_failed`, `generator.timed_out`, `generator.output_rejected`.

- Artefact IDs are stable: `art_<generator>__<node>__<file>` (non-alphanumerics become
  `_`), so regenerating updates the same nodes. Only edges whose `input_version` changed
  are updated (UpdateEdge); edges to nodes no longer read are removed.
- `Artefact.path` is the store key. Core sets two parameters on every generated
  artefact: `sha256` and `file` (the name in the job's output). A draft may not set
  them. The node a draft belongs to must be a component; it becomes the target of the
  artefact's `represents` edge.

### Artefact values (a convention between packs)

Packs meet through the model, so the values a generator records are a shared vocabulary.
A reader must accept their absence.

| Value | Type | Meaning |
| --- | --- | --- |
| `bounding_box_x`, `bounding_box_y`, `bounding_box_z` | Length | Axis-aligned size of the part |
| `volume` | Volume | Solid volume |
| `watertight` | bool | Mesh files only: the mesh is closed |
| `triangle_count` | int | Mesh files only |
| `orientation` | str | `assembly` (as placed in the product; STEP files) or `print` (flat face down on z = 0, ready for a slicer; STL files) |
| `binary_size` | Information | Firmware binaries: size of the file |
| `platform`, `board` | str | Firmware files: the PlatformIO platform and board they were built for |
| `tests_passed` | int | Test reports: test cases that passed |
| `file_count` | int | Source archives: files in the archive |

### Port property conventions (between packs)

The firmware pack reads pins without importing the electronics pack, so these names are
shared vocabulary too:

| Where | Name | Meaning |
| --- | --- | --- |
| `electrical.gpio` port | `gpio` (int), `digital_out`, `pwm`, `adc`, `input_only`, `strapping` (bool), `logic_level` (Voltage) | A pin and its capabilities, from the board file |
| MCU component | `firmware_platform`, `firmware_board`, `firmware_framework` (str) | How to build firmware for it (PlatformIO) |
| `electrical.pwm_input` port | `protocol` (str, optional) | Signal convention; `servo` is an RC servo |
| `electrical.pwm_input` port | `command_range` (range of Angle, optional) | The commanded range: the angles the input will be driven across. The firmware clamps to it; a servo without one is `firmware.input_missing`, one outside the servo's 0 to 180° travel `firmware.range_outside_travel` |
| `electrical.i2c_target` port | `address` (int), `device` (str, optional) | Bus address and device type (e.g. `sht31`) |
| `electrical.i2c_bus` net | member roles `sda`, `scl` (exactly one GPIO each), `target` (I2C targets) | Which member pins are the data and clock lines |

`fdm.print` processes declare `printer_profile` (str, required), `layer_height` (Length)
and `infill_percent` (number).

## Failure handling

A rule or validator that raises becomes a `pack.rule_failed` error finding naming the
pack and rule. It is not "new" if the same rule failed on the previous version. With
`PackRegistry(strict=True)` (all tests) the exception is re-raised instead.

## Later capabilities (not yet implemented)

Catalog sources, solution patterns, exporters, AI tools and prompt fragments,
guide-step templates. Their interfaces are designed when the first pack needs them.

## Rules

- A pack imports only `vibecreate.core`. Never another pack.
- Pack-to-pack data flows through the project model.
- Generators run their jobs only through `core.jobs` sandboxes (no network, non-root,
  read-only root filesystem, resource limits). Libraries such as build123d and tools
  such as PlatformIO live only in the job images; core and packs never import them
  (import-linter contracts).
- Validators are pure functions of model state plus artefacts, and are unit-tested.

## Implemented packs

- `mechanical`: board, printed part, fastener and insert kinds; enclosure port and
  connection types and their rules; the `mechanical.enclosure` generator.
- `fdm`: printer profiles, the `fdm.print` process kind and the `fdm.printability`
  validator.
- `electronics`: board files (JSON), the MCU board, supply and regulator kinds, the
  electrical port, connection and net types with their rules (supply voltage, logic
  level, GPIO output capability, I2C bus roles and addresses, rail current budget) and the
  `electronics.pins` validator (strapping pins, ports that disagree with their board).
- `firmware`: the `firmware.module` kind and the `firmware.platformio` generator (a
  PlatformIO project from templates, compiled and host-tested in the firmware image).

## MVP packs

mechanical, fdm, electronics, firmware, app, procurement, guide, safety.
