# ADR-0003: build123d as the CAD engine

Status: Accepted (2026-12-07)

## Context
We need true solid (B-rep) parametric CAD with STEP and 3MF export, scriptable from
Python, under a licence suitable for a commercial product.

## Decision
Use build123d (Apache-2.0) on OpenCascade. CadQuery is a fallback on the same kernel.
OpenSCAD (mesh only, GPL) and FreeCAD (heavy) are not used for the MVP. AI configures
tested parametric templates; free-form AI geometry is deferred.

## Consequences
CAD runs server-side in sandboxes; browser shows tessellated glTF. In-browser kernels
(replicad/opencascade.js) may be added later for instant slider feedback.
