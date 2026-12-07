# Capability pack interface

Status: draft v0. Finalised in Phase 1.

A capability pack is a Python package under `src/vibecreate/packs/<name>/` that
registers its capabilities with the core through one function:

```python
def register(registry: PackRegistry) -> None: ...
```

## What a pack can register

| Capability | Purpose |
| --- | --- |
| Component kinds | Pydantic/JSON Schema definitions for new component kinds |
| Port types and compatibility rules | Which port types may connect and under what conditions |
| Catalog sources | Parts the pack contributes or knows how to read |
| Solution patterns | Ways to realise a function (for the concept-options step) |
| Generators | Produce artefacts from model nodes (CAD, firmware projects, diagrams) |
| Validators | Check model state and artefacts; return findings with severity |
| Exporters | Write files for external tools (STEP, 3MF, source repos) |
| AI tools and prompt fragments | Typed tools the orchestrator may call |
| Guide-step templates | Instruction and test templates for the build guide |

## Rules

- A pack imports only `vibecreate.core`. Never another pack.
- Pack-to-pack data flows through the project model.
- Generators that execute generated code do so through `core.jobs` sandboxes.
- Validators are pure functions of model state plus artefacts, and are unit-tested.

## MVP packs

mechanical, fdm, electronics, firmware, app, procurement, guide, safety.
