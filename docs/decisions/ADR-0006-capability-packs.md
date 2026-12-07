# ADR-0006: General core plus capability packs

Status: Accepted (2026-12-07)

## Context
VibeCreate must support many unrelated product categories without redesigning its
architecture for each one.

## Decision
A domain-agnostic core plus capability packs registered through one interface
(pack-interface.md). Core never imports packs; packs never import each other. Enforced
by an automated import-boundary check in CI. Machines (printers, later laser cutters)
are user-configured profiles, not code. Integrations such as Home Assistant or MQTT
are optional packs.

## Consequences
New categories add packs, catalog parts and templates. Test: reference products R3 and
R4 must be added with zero changes to core.
