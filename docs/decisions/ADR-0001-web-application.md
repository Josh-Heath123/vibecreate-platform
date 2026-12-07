# ADR-0001: VibeCreate is a web application

Status: Accepted (2026-12-07)

## Context
VibeCreate needs AI calls with server-held keys, heavy CAD and firmware builds,
shareable projects, and device flashing.

## Decision
Build a web application (browser front end, server back end). Flash devices from the
browser via Web Serial. No desktop app for the MVP.

## Consequences
CAD and build jobs run on our servers (cost, sandboxing). Requires auth and
multi-tenancy before external users. A local desktop helper may be added later.
