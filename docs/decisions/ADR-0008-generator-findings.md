# ADR-0008: A generator's artefacts step may return findings

Status: accepted (2026-12-09). Extends the generator interface in docs/pack-interface.md.

## Context
A generator has three pure parts: `read` (model -> inputs or findings), `job` (inputs ->
sandbox job) and `artefacts` (inputs and job result -> artefact drafts). Until TASK-0005,
only `read` could report findings. A job that ran to completion but whose work failed
(the firmware generator's compile errors and failing host tests) could only be reported
by exiting non-zero, which `run_generator` turns into the generic `generator.job_failed`
with a stderr tail, or by raising in `artefacts`, which becomes `pack.rule_failed`.
Neither names the failure in the pack's terms, and raising breaks the rule that pack
failures of the product (as opposed to bugs in pack code) are findings, not exceptions.

## Decision
`GeneratorSpec.artefacts` returns `list[ArtefactDraft] | list[Finding]`, mirroring `read`.

- A job exits 0 when it ran to completion, and reports in its own output whether its
  work succeeded (the firmware job writes `result.json`).
- `artefacts` turns a failed outcome into the pack's findings (for example
  `firmware.build_failed`, `firmware.tests_failed`) with the relevant log excerpt.
- If `artefacts` returns any finding, `run_generator` returns those findings, stores
  nothing and builds no change set.
- A non-zero exit, a timeout or rejected output still mean the job itself failed and
  remain `generator.job_failed`, `generator.timed_out` and `generator.output_rejected`.

## Consequences
- Packs report product failures with their own codes; core stays unaware of what a job
  does.
- A failed generation leaves no artefacts: logs of a failed build reach the user only
  through the finding's excerpt. If full logs of failed runs are needed later, they need
  their own home (for example a job log store), not partial artefacts.
- Jobs must be written to exit 0 for "ran, but the work failed" and non-zero only for
  "could not run". This is a convention for job scripts, documented in
  docs/pack-interface.md.
