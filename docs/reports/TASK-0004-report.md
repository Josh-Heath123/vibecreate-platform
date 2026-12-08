# TASK-0004 report: CAD pipeline spike (sandboxed build123d, first real packs)

Branch: task/0004-cad-spike    Commits: df05232 46774d9 41bf35b 3f22549 36d2ed9 a764ec7 2716317 0bb7979; thinker follow-ups 22f9171 a4f31f0 a3c9457 (+ this update)    Date: 2026-12-08

## Summary
R1 now goes from the project model to printable files:
- The new `mechanical` pack reads R1 through change-set-built model data and runs a build123d enclosure script as an untrusted job.
- The job runs in a Docker sandbox: no network, non-root user, read-only root filesystem, resource limits.
- The STEP and STL outputs go into a content-addressed store and come back as Artefact nodes in one change set. Each artefact `represents` its part and is `generated_from` the nodes that part was made from.
- The new `fdm` pack checks them against a JSON printer profile.
- Changing R1's wall thickness makes the artefacts stale, and regenerating gives new hashes and fresh artefacts.

`just check` passes (306 tests) and the 16 Docker tests pass locally. All acceptance criteria are met except one I could not verify: the CI CAD job has not run yet, because the branch has not been pushed.

## Files changed
- **`core/jobs/`** (production code):
  - `runner.py`: `JobSpec`, `JobResult`, the `JobRunner` protocol and `FakeJobRunner` (in-process, for unit tests).
  - `docker.py`: `DockerJobRunner`, which calls the `docker` CLI through `subprocess`, plus output collection.
  - `__init__.py`: `run_job(spec)`.
- **`core/storage/artefacts.py`**: the `ArtefactStore` protocol and `LocalArtefactStore`, which stores files as `<sha256>.<ext>`. The default root is `var/artefacts`, which is git-ignored.
- **`core/packs/generators.py`**: `GeneratorSpec`, `GeneratorInputs`, `ArtefactDraft` and `RegisteredGenerator`.
- **`core/packs/registry.py`**: adds `registrar.generator(name, spec)` and `registry.generator(name)`.
- **`core/packs/generate.py`**: `run_generator` and `artefact_id`.
- **`packs/mechanical/`**:
  - `kinds.py`: the kinds, port and connection types and rules moved from the fixture pack (see Decisions 8).
  - `enclosure.py`: `enclosure_inputs`, the job, the artefact drafts and the `GENERATOR` spec.
  - `cad/enclosure_job.py`: the build123d and trimesh script. It runs only in the image and is never imported.
  - `__init__.py`: `register`.
- **`packs/fdm/`**:
  - `profiles.py`: `PrinterProfile` and `load_profiles`.
  - `printers/*.json`: two generic example profiles.
  - `printability.py`: the validator.
  - `__init__.py`: `register(registrar, profiles=None)`.
- **`infra/images/cad/`**: the `Dockerfile` and pinned `requirements.txt`.
- **`backend/scripts/cad_r1.py`**: the script behind `just cad-r1`.
- **`justfile`**: adds `cad-image`, `cad-r1 [profile]` and `test-docker`.
- **`.github/workflows/ci.yml`**: a new `cad` job. It builds the image with buildx and the GitHub Actions layer cache, then runs `pytest -m docker`.
- **`backend/pyproject.toml`**:
  - pytest: a `docker` marker, excluded by default.
  - mypy: also checks `scripts/` and excludes `/cad/`.
  - import-linter: a third contract forbidding `build123d`, `trimesh` and `OCP` anywhere in `vibecreate`. This needs `include_external_packages = true`.
- **Tests**:
  - Fixtures:
    - `fixtures/fixture_pack.py`: the enclosure items are moved out, and `register_all()` registers mechanical, fdm and the fixture pack.
    - R1: new data (Decisions 5 and 6) and new kind names.
    - R2 and R3: the new kind names, `fdm.print` and `printer_profile`.
    - New `fixtures/second_board.py`, `fixtures/fake_cad.py` and `fixtures/generation.py`.
  - Updated tests (new kind and rule-code names, hole positions kept):
    - `conftest.py`
    - `test_model_changes.py`, `test_model_dependencies.py`, `test_reference_products.py`
    - `test_registry.py` (generators added to the duplicate-name test)
  - New test files:
    - `test_jobs.py`, `test_jobs_docker.py`
    - `test_storage.py`, `test_generators.py`
    - `test_mechanical.py`, `test_fdm.py`, `test_cad_docker.py`
- **Docs**: `docs/pack-interface.md` (v0.3: generators, artefact value convention, implemented packs) and `docs/glossary.md` (Generator, Sandbox job, Printer profile). The task file is also committed.

## Decisions made
1. **`artefacts(inputs, result)` instead of `artefacts(result)`.** The job's output alone does not say which model node a file belongs to. Without the inputs, the sandboxed job would have to echo node IDs back, so untrusted output would choose provenance. `run_generator` also checks that every draft's node was read. See Deviations.
2. **Where things live.** Generator types are in `core/packs/generators.py` and `run_generator` is in `core/packs/generate.py`. Putting them anywhere that `core/model/changes.py` imports would create an import cycle.
3. **Generated artefacts carry two core parameters,** `sha256` and `file`. `Artefact.path` is the store key. *Superseded by the thinker follow-ups:* the part a file belongs to was first a `for_node` parameter; it is now a `represents` edge (Artefact → Component), and the fdm validator follows that edge to find the print process.
4. **Enclosure target = the printed base.** `enclosure_inputs` walks from the base:
   - boss → press fit → insert → fastened → screw → fastened → board hole;
   - base lid joint → snap fit → lid.

   It needs exactly one `mechanical.board`.
   - The read set is every node and connection on those paths: 24 nodes for R1. It does not include the display, the buttons or the requirements.
   - Findings:
     - `mechanical.enclosure_input_missing`
     - `mechanical.enclosure_not_a_printed_part`
     - `mechanical.enclosure_board_not_found`
     - `mechanical.hole_outside_board`
     - `mechanical.cutout_outside_lid`
5. **Positions** are optional `x`/`y` Length properties on `clearance_hole` and `panel_cutout` ports, in a board frame (origin at a board corner). A cutout's `x`/`y` is its centre. The lid cutouts are the "display window" and the "button positions"; the generator does not care what goes through them, which is why a board with no display needs no special case.
6. **R1 additions**, all through the existing components change set:
   - Board: `length` 70, `width` 50, `thickness` 1.6 and `component_height` 12 mm; hole positions.
   - Base: `clearance` 2 mm and `standoff_height` 5 mm.
   - Lid cutouts: positions.
   - Print processes: `printer_profile`.
   - `req_clearance` now has subject `cmp_base.clearance`, so it is evaluated (met).

   Clearance is read from a parameter, not from the requirement: by structure alone the generator cannot tell `req_clearance` from `req_wall`, since both are "≥ 2 mm" (friction 3).
7. **Design constants in the template** (not R1 values):
   - floor = wall thickness;
   - boss diameter = insert outer diameter + 2 × wall;
   - a blind insert hole the full standoff height;
   - inner height = standoff + board thickness + component height + clearance;
   - the lid lip is 3 mm high, min(wall, 1.6 mm) wide, with a 0.3 mm gap.

   Both parts are modelled in assembled orientation. STEP files are written that way; STL files are written in print orientation, with the lid turned over (thinker follow-up 3).
8. **Moved to `mechanical`:**
   - Component kinds: `board`, `printed_part`, `fastener` and `insert`.
   - Port types: clearance hole, threaded male and female, insert body and boss, panel mount and cutout, lid joint.
   - Connection types: `fastened` (coupled on `thread`), `press_fit` (coupled on `outer_diameter`), `panel_mount` and `snap_fit`.
   - The `same_thread`, `clearance` and `cutout_size` rules. Their codes are renamed from `fixture.*` to `mechanical.thread_mismatch`, `mechanical.no_clearance` and `mechanical.cutout_too_small`.

   The fixture pack keeps the servo, shaft and belt types, the electrical and data types, the display and button kinds, and the port-pair whitelist validator. The whitelist spans all packs (TASK-0003 friction 9, still open).
9. **The process kind `fdm_print` became `fdm.print`** in all fixtures. R2 and R3 print processes also get `printer_profile`, so they keep zero findings.
10. **fdm findings:** `fdm.profile_missing` is a warning (printability is not checked) and `fdm.unknown_profile` is an error. Only artefacts that record `watertight` (the STL files) can fail `fdm.mesh_not_watertight`. The size check uses the bounding box, sorted, against the sorted build volume.
11. **Profiles:** the profile ID is the file name, and a later folder overrides an earlier one. The example files are in `packs/fdm/printers/`, because `profiles.py` is the module name. `fdm.register` takes an optional `profiles` keyword; `just cad-r1` passes `--profiles DIR` folders through.
12. **Sandbox details beyond the task:**
   - The job runs as the host UID:GID, so outputs are owned by the back end, or as 65534 if the back end is root. The image's own user is 10001.
   - `--memory-swap` equals `--memory`.
   - `/tmp` is a 64 MB `noexec` tmpfs and `/in` is read-only.
   - Output is read only after the container stops, with `lstat`. Any symlink or other non-regular file rejects the whole output, because a symlink could point at a host file.
   - An unreadable file also rejects the output.
   - The default output limit is 200 MB and logs are truncated to 64 KB.
13. **Docker tests** are excluded by default through pytest `addopts` (`-m "not docker"`); `just test-docker` and the CI CAD job run `-m docker`. They use the CAD image, so CI builds one image only.
14. **Boundaries:** the two required contracts already existed (from TASK-0001) and still hold. I added the CAD-library contract and checked that it catches a probe `import trimesh` in a pack.
15. **The job boundary uses plain millimetre floats** (`*_mm` keys in `inputs.json` and `manifest.json`). Units are converted in `job_parameters`, and turned back into Length and Volume quantities in `artefacts`.

ADR candidates: decision 1 (the generator interface), decision 3 (how an artefact is tied to its part) and friction 1.

## Commands run and results
| Command | Result |
| --- | --- |
| `just check` | pass: Ruff clean, mypy strict, import contracts 3 kept / 0 broken, pytest 306 passed and 16 deselected (warnings as errors), Vitest 3 passed |
| `just test-docker` | pass: 16 passed in 27 s (11 sandbox tests, 4 of them the write-outside-`/out` variants; 5 real CAD) |
| `just cad-r1` | Findings: none; four files, both STL watertight (output below) |
| `just cad-r1 generic_small_180` | Findings: none (R1 fits 180 mm) |
| `grep -rn "type: ignore" backend/` | no hits |
| grep for product terms in `core/` outside `core/model` | 2 docstring hits: `runner.py` ("Core knows nothing about what a job does: CAD, firmware builds...") and `generate.py` (example file name `base.stl`) |

```
$ just cad-r1
Printer profile: generic_bedslinger_220 (Generic bed-slinger 220 x 220 x 250 mm)
Generation took 3.0 s
Findings: none
base.step  /home/flosh/code/vibecreate/var/artefacts/7abfb813...029.step
           78.8 mm x 58.8 mm x 23 mm
base.stl   /home/flosh/code/vibecreate/var/artefacts/f5c10842...0c1d.stl
           78.8 mm x 58.8 mm x 23 mm, watertight: True
lid.step   /home/flosh/code/vibecreate/var/artefacts/00c3699d...eed.step
           78.8 mm x 58.8 mm x 5.4 mm
lid.stl    /home/flosh/code/vibecreate/var/artefacts/5d69c792...c84.stl
           78.8 mm x 58.8 mm x 5.4 mm, watertight: True
```

### Timings (WSL2, 4 CPUs, 5.8 GB)
| What | Time |
| --- | --- |
| Image build, first ever (pulls `python:3.12-slim`, downloads wheels) | 2 min 3 s |
| Image build, `--no-cache` (base image present) | 1 min 41 s |
| Image build, layers cached | 2.4 s |
| R1 generation, cold (first job after a fresh image build) | 4.4 s |
| R1 generation, warm | 2.5 to 3.3 s (5 runs) |
| `just cad-r1` end to end, warm | about 2.8 s |

"Generation" is `run_generator`: read, container start, build123d for both parts, STEP and STL export, trimesh, and storing the files. Image size: **1.64 GB**.

## Acceptance criteria
- [ ] `just check` passes (above); **the CI CAD job is not yet verified.** It is written (`.github/workflows/ci.yml`, job `cad`), and its steps match `just cad-image` plus `just test-docker`, which pass locally. It will run on the first push or PR. I did not push.
- [x] `just cad-r1` produces base and lid STEP and STL, all watertight, with zero errors (zero findings) on the default profile. Output above; also `test_cad_docker.py::test_r1_on_the_default_profile` (checks the STEP header, watertight and the bounding box 78.8 × 58.8 × 23.0 mm).
- [x] The small printer profile with an enlarged board (190 mm) gives `fdm.exceeds_build_volume`:
  - `test_cad_docker.py::test_small_printer_with_an_enlarged_board` (real CAD)
  - `test_fdm.py::test_small_printer_with_an_enlarged_board_exceeds_the_build_volume` (fake CAD; four findings, one per artefact). The same board passes on the default profile.
- [x] Sandbox tests (`test_jobs_docker.py`):
  - `test_a_job_that_opens_a_network_socket_fails`
  - `test_a_job_that_sleeps_past_the_timeout_is_killed` (`timed_out`, exit code None, killed within the 3 s timeout)
  - `test_a_job_that_writes_outside_out_fails` (`/etc`, `/in`, `/home`, `/`)
  - `test_the_job_user_is_not_root`
  - `test_output_over_the_size_limit_is_rejected`
  - Also: `test_the_job_has_no_capabilities` (CapEff 0, NoNewPrivs 1), `test_a_symlink_in_the_output_is_rejected`, and `test_a_job_reads_inputs_and_writes_outputs`.
- [x] Second board test with no R1-specific code in the generator: a 100 × 60 mm board, 3 M2.5 holes (one off the rectangle), no display, one connector cutout, the small printer, built with only the real mechanical and fdm packs.
  - `test_cad_docker.py::test_second_board_without_r1_code` (real CAD, zero findings, watertight)
  - `test_mechanical.py::test_reads_a_different_board_with_three_holes_and_no_display`
  - `test_mechanical.py::test_generates_the_second_board`
  - `test_mechanical.py::test_the_generator_has_no_r1_specific_code` (no `cmp_`, `prt_`, `r1`, `display` or `button` in the generator or the CAD script)
- [x] Regeneration test (5.4): `test_cad_docker.py::test_regeneration_after_a_wall_change` (real CAD) and `test_mechanical.py::test_changing_the_wall_makes_artefacts_stale_and_regenerating_fixes_it` (fake CAD). Wall 2.4 → 3 mm: all four artefacts stale; after regenerating, all four have a new `sha256` and none is stale. The core-level version with a toy generator is `test_generators.py::test_regenerating_after_a_change_updates_the_same_artefact`.
- [x] Timings: above.

## Report: extra sections

### 1. Base and lid (description; Malcolm to add slicer screenshots)
I checked the geometry by loading the STEP files with build123d in the image:
- The base has 8 cylindrical faces with radii 2.0 and 4.7 mm.
- The lid's top face has 3 inner loops.

- **Base:** an open box, 78.8 × 58.8 × 23.0 mm outside, with 2.4 mm walls and floor and a 74 × 54 mm cavity. It has four Ø9.4 mm bosses, 5 mm tall, at the board's hole positions (3.5 mm in from each corner), each with a Ø4 mm blind hole for an M3 heat-set insert (Ø4.6 mm). The board sits on the bosses, with 2 mm clearance to the walls. Volume about 25,400 mm³, about 1,000 triangles. Its STL and STEP are both floor down.
- **Lid:** a 78.8 × 58.8 × 2.4 mm plate with a 3 mm locating lip (1.6 mm wide, 0.3 mm gap per side) that drops inside the base walls. It has a 31 × 16 mm display window centred at (35, 32) mm in the board frame, and two 6.5 mm square button holes at (15, 12) and (55, 12). Its STEP is in assembled orientation (lip down); its STL is in print orientation, turned 180° about x so the plate is on the bed and the lip points up. Total height 5.4 mm, volume about 10,900 mm³.
- No fillets, chamfers, USB opening or screw access. "Snap fit" is a friction lip only.

### 2. Friction log
1. **`artefacts(result)` could not know which node a file belongs to** → I added `inputs` (Decision 1). Fix the signature in the task template.
2. **No "belongs to" relation for an artefact.** The provenance edges are all `generated_from`, to every node read, so "the base STL" and "the lid STL" are indistinguishable in edges.
   - I recorded `for_node` as a parameter.
   - The same coarseness means over-staleness: changing a lid cutout makes the base STL stale too, because both come from one read.
   - Options: an edge or field for the owning node (a core entity change, so an ADR), or a read set per draft.
   - **Resolved by thinker follow-ups 1 and 2.**
3. **Requirements cannot be read as generator inputs by meaning.** "Clearance ≥ 2 mm" and "wall ≥ 2 mm" look the same without a subject. → Values are read from parameters, and the requirement points at the parameter. → The convention "generators read parameters, requirements check them" is worth writing down.
4. **No coordinate frames in the model.** Positions are `x`/`y` Length properties in an implicit board frame. It works for one board in one box. R3 and R4 (brackets and moving parts) will need placements: a frame per component and transforms on connections.
5. **No UpdateEdge.** A changed `input_version` needs RemoveEdge + AddEdge with the same ID. It works, because operations apply in order, but it makes regeneration diffs noisier. `describe` shows a remove and an add.
6. **Process parameters have no spec.** `process_kind` registers no parameters, so core does not check `printer_profile` (string), `layer_height` or `infill_percent`. The fdm validator checks the profile itself. Artefact parameters are unchecked too. → Allow parameter specs on process kinds.
7. **User configuration for packs.** `register(registrar)` has nowhere to get user data such as printer profiles; I added an optional keyword. Long term this belongs in settings or per-project data (profiles are "user data" in the glossary).
8. **Artefact value names are a cross-pack convention** (`bounding_box_*`, `watertight`). They are documented in `pack-interface.md`, but nothing enforces them. A misspelt name silently skips the fdm check.
9. **The fixture port-pair whitelist** (TASK-0003 friction 9) now names port types owned by another pack, the mechanical one. It still works; it would be cleaner as allowed pairs on connection types.
10. **The enclosure read walks the graph by hand** (port → connection → port → owner, with type filters). A small "follow link of type X to a port of type Y" helper in core would serve every pack.

### 3. Does anything suggest build123d is the wrong kernel (ADR-0003)?
No. Observations:
- The algebra API (`Pos(...) * Box(...)`, `+`, `-`) made a parametric base and lid about 50 lines. Every solid was valid on the first try. The STL from `export_stl` was watertight per trimesh without repair.
- build123d 0.14.0 depends on `cadquery-ocp-novtk`, so no VTK.
- Speed is fine: about 1 to 2 s of a 2.5 s warm job is Python import plus OCCT; the geometry itself is fast.
- **Image size (1.64 GB) is the cost.** It is mostly OCP plus unrequested dependencies of build123d (`ipython`, `scipy`, `ezdxf`, `svgpathtools` and others). A slimmer image needs a constraints file or a multi-stage build; it does not need another kernel.
- Watch item: `build123d` is pre-1.0 and its API moved between minor versions (the `align` tuples, the export functions). Pin exact versions, as done here.

## Thinker follow-ups
Decisions on this report, applied on the same branch, one commit each, with `just check` passing after each:

1. **`represents` edge replaces `for_node`** (22f9171). New edge type `represents`, Artefact → Component, not dependency-carrying, in `EDGE_RULES` and the edge table in `docs/project-model.md`.
   - `run_generator` adds one `represents` edge per artefact, to the draft's `node_id`. A draft whose node is not a component is `generator.bad_draft`.
   - The `for_node` parameter is gone. The fdm validator follows `represents` to find the print process.
   - Tests: `test_model_edges.py` (rule table, allowed node types), `test_generators.py` (the edge is added; a non-component draft is rejected), plus the existing fdm and mechanical tests, which now find artefacts through the edge.
2. **Per-artefact inputs** (a4f31f0). `ArtefactDraft.inputs` is a subset of the read set: the nodes that file was made from. `None` means everything read, so the toy generators need no change.
   - `run_generator` links each artefact's `generated_from` edges to its own subset. It rejects ids outside the read set and an empty subset (`generator.bad_draft`).
   - The enclosure generator declares them per part:
     - base: the base, the board and the hole chains (inserts, screws and their connections);
     - lid: the lid, its snap fit, the base (its wall and clearance set the lid's outer size) and the board (its size).
   - Tests: `test_mechanical.py::test_changing_only_the_lid_leaves_the_base_files_fresh` (lid wall 2.4 → 3 mm: exactly `lid.step` and `lid.stl` are stale), `test_reads_r1` (both per-part sets), `test_generators.py::test_each_artefact_is_generated_from_its_own_inputs` and two new bad-draft cases.
   - A change to the base still makes the lid stale, because the lid's size depends on the base's wall and clearance. Provenance is per node, not per parameter.
3. **STL in print orientation, STEP in assembly orientation** (a3c9457). The CAD script turns each part into print orientation for the STL only: the base as is, the lid 180° about x and moved onto z = 0.
   - The manifest records `orientation` (`{"step": "assembly", "stl": "print"}`) and `print_rotation_deg` per part. Each artefact carries an `orientation` value, added to the artefact value convention in `pack-interface.md`.
   - A 180° turn leaves the bounding box sizes unchanged, so the recorded sizes hold for both files.
   - Tests: `test_cad_docker.py::test_stl_files_are_in_print_orientation` (real CAD). It sums the area of the triangles lying on the lowest z in each binary STL: 87% of the footprint for the lid in print orientation. The same check on the lid assembled gives 9%, standing on its lip. The test requires more than 80%. `test_mechanical.py` checks the `orientation` values.
4. **This section**, and the eight open questions in the PR body.

Open questions after the follow-ups: question 2 is answered (follow-ups 1 and 2). Questions 1 and 3 to 8 stay open.

## Deviations from the task
- **`GeneratorSpec.artefacts` takes `(inputs, result)`, not `(result)`** (Decision 1, friction 1).
- **`enclosure_inputs` reads clearance from the base's `clearance` parameter** (the requirement points at it), not from the requirement itself (Decision 6). The task allows either.
- **`just boundaries` already had both required contracts** (TASK-0001); I added a third rather than duplicating them.
- **The CI CAD job is unverified** until the branch is pushed.
- **Thinker follow-ups** (above) change the artefact model: a new `represents` edge type, approved by the thinker.
- **Not delivered here:** a rendered image of the parts. Report section 1 is a description; Malcolm to add slicer screenshots.

## Tool and dependency versions
- Back end: **no new dependencies** (`uv.lock` unchanged).
- CAD image (`infra/images/cad/requirements.txt`), the latest PyPI releases on 2026-12-08:
  - **build123d 0.14.0** (requires Python >=3.11,<3.15)
  - **trimesh 5.2.2** (>=3.10)
  - pulled in by them: numpy 2.5.5 and cadquery-ocp-novtk 8.0.x
  - base image `python:3.12-slim`, with `libgl1`, `libglib2.0-0` and `libxrender1` for OCP
- CI: `docker/setup-buildx-action@v4` (latest v4.4.1) and `docker/build-push-action@v7` (latest v7.4.0).
- Local: Docker Engine 29.10.1.

## Open issues and questions for the thinker
1. Accept `artefacts(inputs, result)` as the generator interface (ADR)?
2. How should an artefact name the part it is a model of: the `for_node` parameter (now), a new edge type, or a field on Artefact? And should provenance be per file, to avoid the over-staleness in friction 2? **Answered:** a `represents` edge and per-artefact inputs (Thinker follow-ups 1 and 2).
3. Coordinate frames and placements (friction 4): design before R3/R4 CAD?
4. Parameter specs for process kinds (friction 6)?
5. Where do pack user settings (printer profiles) live long term: app settings, per user, or per project (friction 7)?
6. Should core offer an `UpdateEdge`, or a helper that follows links by type (friction 5 and 10)?
7. The CAD image is 1.64 GB. Worth slimming (constraints file, multi-stage) before deployment?
8. Should `just check` also run the Docker tests when Docker is available, or stay as is (CI-only, plus `just test-docker`)?
