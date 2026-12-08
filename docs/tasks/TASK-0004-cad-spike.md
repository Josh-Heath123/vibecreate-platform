# TASK-0004: CAD pipeline spike (sandboxed build123d, first real packs)
Phase: 0 (spike B, kept as production code where marked)   Depends on: TASK-0003   Size: L

## Objective
Prove the path from model to printable files: read R1 from the project model, generate a
parametric enclosure (base and lid) with build123d inside a sandboxed Docker job, record
the outputs as Artefact nodes through a change set, check them against a configurable
printer profile, and show that changing a model value makes the artefacts stale and
regenerates them. This is also the first time real packs (`mechanical`, `fdm`) exist, so
it tests the pack boundary for real.

## Context
- Read: `docs/architecture.md`, `docs/project-model.md` (v0.2), `docs/pack-interface.md`,
  ADR-0003 (build123d), ADR-0006, ADR-0007, `docs/safety-policy.md`, TASK-0003 report.
- Inspect existing code before changing it. No AI calls, no database, no front end.
- The generator here is a hand-written template, but it must run through the same sandbox
  that AI-written CAD code will use later. Treat it as untrusted code.

## Requirements

### 1. Sandboxed job runner (`core/jobs/`, production code)
1. `run_job(spec: JobSpec) -> JobResult`. `JobSpec`: image, command, input files (copied
   in read-only), timeout, memory and CPU limits, max output size. `JobResult`: exit code,
   stdout/stderr (truncated to a limit), output files, duration, `timed_out`.
2. Implementation calls the `docker` CLI through `subprocess` (no Docker SDK dependency).
   Every job runs with: `--network none`, non-root user, `--read-only` root filesystem,
   writable `/out` only (plus a small tmpfs `/tmp`), `--cap-drop ALL`,
   `--security-opt no-new-privileges`, `--pids-limit`, memory and CPU limits, and is
   removed afterwards. Defaults: 120 s timeout, 2 GB memory, 2 CPUs (WSL has 6 GB).
3. A `JobRunner` protocol with the Docker implementation and an in-process fake for unit
   tests. Core knows nothing about CAD.

### 2. CAD image (`infra/images/cad/`)
1. Dockerfile on Python 3.12 slim with `build123d` and `trimesh` pinned to the latest
   releases that support Python 3.12 (check PyPI; report the versions). Non-root user.
2. `just cad-image` builds it. Note the image size in the report.

### 3. `packs/mechanical` (first real pack)
1. Registers what the enclosure needs: component kinds (e.g. `mechanical.board`,
   `mechanical.printed_part`, `mechanical.fastener`, `mechanical.insert`), mechanical
   port types and connection types (`mechanical.fastened` coupled on `thread`, press fit
   coupled on `outer_diameter`), moving them out of the test fixture pack. The fixture
   pack keeps only what no real pack provides yet.
2. **Enclosure generator.** A pure function `enclosure_inputs(version, enclosure_id) ->
   EnclosureInputs | list[Finding]` reads everything the generator needs from the model
   (board size, mounting-hole positions and thread, display window, button positions,
   wall thickness and clearance from requirements or parameters, insert outer diameter),
   with findings for anything missing. This is the generator's `read` step (section 5).
   Then a build123d script, run in the sandbox,
   writes `base.step`, `base.stl`, `lid.step`, `lid.stl` and `manifest.json` (per part:
   bounding box, volume, watertight, triangle count, computed with trimesh in the job).
3. Add to the R1 fixture any parameters or port properties the inputs need (positions as
   Length quantities). Add them through change sets, as before.
4. The generator must not hard-code R1. Second test case: the same generator with a
   different board (other size, 3 holes, no display) produces valid output.

### 4. `packs/fdm`
1. `PrinterProfile` (name, build volume x/y/z, nozzle diameter, layer height, optional
   notes) loaded from JSON files. Ship two generic example profiles (a 220x220x250 mm
   bed-slinger, a 180x180x180 mm small printer). No brand names in code; users add their
   own profile file. The selected profile id is a parameter on the `fdm_print` Process.
2. Registers process kind `fdm.print` and a model validator: each Artefact generated
   from a component produced by an `fdm.print` process must fit the selected profile's
   build volume (any axis-aligned orientation of the bounding box counts), else
   `fdm.exceeds_build_volume` (error). Non-watertight mesh: `fdm.mesh_not_watertight`
   (error). Wall thinner than 2 x nozzle diameter where the model states the wall
   thickness: `fdm.wall_too_thin` (warning). Validators read only the model, never files.
3. `mechanical` and `fdm` must not import each other. They meet only through the model.

### 5. Generators, artefact store and regeneration (core, production code)
1. Add generators to the pack interface: `registrar.generator(name, spec)`. A
   `GeneratorSpec` has three pure parts: `read(version, target_id) -> GeneratorInputs |
   list[Finding]` (inputs plus the ids of every node it read), `job(inputs) -> JobSpec`,
   and `artefacts(result) -> list[ArtefactDraft]` (file, media type, manifest values,
   which target node each file belongs to). Update `docs/pack-interface.md` to match and
   note it in the report. Core never imports a pack; it finds generators by name.
2. `core/storage`: a content-addressed local artefact store (`var/artefacts/<sha256>.<ext>`,
   root configurable, git-ignored) behind a small `ArtefactStore` protocol, so MinIO/S3
   can replace it later.
3. `core` function `run_generator(version, registry, name, target_id, runner, store) ->
   ChangeSet | list[Finding]`: read, run the job, store files, and build one change set
   that adds or updates Artefact nodes (path, media type, sha256, manifest values as
   Length/Volume quantities) with `generated_from` edges carrying `input_version` for
   every node that was read. It does not apply the change set.
4. Regeneration test: change R1's wall thickness, confirm `is_artefact_stale` is true for
   the artefacts, regenerate, confirm new sha256 and not stale.

### 6. Developer commands
`just cad-r1 [profile]` generates R1 and prints findings and output paths. Malcolm will
open the STL files in a slicer to look at them.

## Constraints
- New runtime dependencies in the backend: none. `build123d` and `trimesh` live only in
  the CAD image, never in the backend environment. Core and packs must not import them.
- Docker-dependent tests are marked `docker`. The main CI job runs everything else with
  the fake runner. Add a separate CI job that builds the CAD image (with layer caching)
  and runs the `docker` tests.
- `just boundaries` gains contracts for: packs do not import each other; core does not
  import packs.
- mypy strict, warnings as errors, as before.

## Acceptance criteria
- [ ] `just check` passes; the CI CAD job passes.
- [ ] `just cad-r1` produces base and lid STEP and STL, all watertight, with zero errors
      on the default profile.
- [ ] Small printer profile with an enlarged board gives `fdm.exceeds_build_volume`.
- [ ] Sandbox tests: a job that opens a network socket fails; a job that sleeps past the
      timeout is killed and reported `timed_out`; a job that writes outside `/out` fails;
      the job's user is not root; output over the size limit is rejected.
- [ ] Second-board test passes with no R1-specific code in the generator.
- [ ] Regeneration test (5.3) passes.
- [ ] Report includes timings: image build, cold and warm generation for R1.

## Report: extra sections required
1. Screenshots or a short description of the base and lid as seen in a slicer or viewer
   (Malcolm can supply screenshots afterwards).
2. Friction log: where the model, pack interface or ADR-0003 got in the way.
3. Anything that suggests build123d is the wrong kernel (ADR-0003 revisit trigger).

## Out of scope
AI-written CAD, three.js viewer, slicing and G-code, 3MF, multi-material, assembly CAD
for R3/R4, database persistence, API endpoints.
