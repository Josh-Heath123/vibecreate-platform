# ADR-0005: AI orchestration with the Claude API in our own loop

Status: Accepted (2026-12-07)

## Context
Users must approve AI changes; reliability must come from verification, not model trust.

## Decision
Use the Claude API with tool use and structured outputs. A fixed, code-driven pipeline
for new projects and a single tool-using loop for edits. AI returns change sets, never
writes state. No internal multi-agent framework or internal MCP. Model per step is
configurable. An evaluation set from the reference products runs before releases.

## Consequences
We own the loop (more code) but gain approval pauses, logging and cost control.
