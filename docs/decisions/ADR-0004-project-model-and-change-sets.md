# ADR-0004: Versioned project model with change sets

Status: Accepted (2026-12-07)

## Context
The defining capability is connected change propagation across disciplines. Relying on
chat history is unreliable and untestable.

## Decision
All project state lives in a typed, versioned engineering graph (see project-model.md)
stored as JSONB in Postgres. All edits, from users or AI, are change sets that are
schema-validated, rule-checked, shown as a diff and applied on approval. Artefacts record
provenance; a dependency walk marks dependents stale after a change.

## Consequences
Every module reads one source of truth. Undo and history come for free. The schema is
the most important design artefact and is frozen as v1 at the end of Phase 1.
