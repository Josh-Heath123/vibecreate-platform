# Capability pack interface

Status: draft v0.2 (TASK-0003). Finalised in Phase 1. Decisions: ADR-0006, ADR-0007.

A capability pack is a Python package under `src/vibecreate/packs/<name>/` that
registers its capabilities through one function:

```python
def register(registrar: PackRegistrar) -> None: ...
```

`PackRegistrar` is obtained with `registry.for_pack("<name>")`. Every registration it
makes is stamped with the pack name, so findings and errors can name the pack.
Registering a name that already exists is an error at registration time.

## Model registrations (implemented)

| Call | Registers |
| --- | --- |
| `component_kind(name, properties=...)` | A component kind with a property spec |
| `process_kind(name, ...)` | A process kind |
| `port_type(name, domain, properties=..., max_connections=None)` | A port type. Domain lives here, not on ports |
| `connection_type(name, domains, propagation="boundary" or "coupled", coupled_properties=())` | A connection type |
| `net_type(name, member_port_types, propagation=..., coupled_properties=(), validator=None)` | A net type and optional validator over all members |
| `compatibility_rule(port_type_a, port_type_b, rule)` | A rule for an unordered pair of port types |
| `validator(name, fn)` | A whole-model validator: `fn(version, ctx) -> list[Finding]` |

Rules receive a read-only context (`ConnectionContext`: the connection, both components,
both ports and their specs, the version; `NetContext` similarly for nets). Rules only run
on ports that already passed their property spec.

## Failure handling

A rule or validator that raises becomes a `pack.rule_failed` error finding naming the
pack and rule. It is not "new" if the same rule failed on the previous version. With
`PackRegistry(strict=True)` (all tests) the exception is re-raised instead.

## Later capabilities (not yet implemented)

Catalog sources, solution patterns, generators, exporters, AI tools and prompt fragments,
guide-step templates. Their interfaces are designed when the first pack needs them.

## Rules

- A pack imports only `vibecreate.core`. Never another pack.
- Pack-to-pack data flows through the project model.
- Generators that execute generated code do so through `core.jobs` sandboxes.
- Validators are pure functions of model state plus artefacts, and are unit-tested.

## MVP packs

mechanical, fdm, electronics, firmware, app, procurement, guide, safety.
