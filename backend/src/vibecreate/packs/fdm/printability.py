"""The FDM printability validator. It reads only the model, never artefact files.

For every Process of kind ``fdm.print``, the ``printer_profile`` parameter names a
printer profile. The parameter is required by the kind's parameter specs, so a process
without one is a core ``process.missing_value`` error and is not checked here. Checks:

- ``fdm.unknown_profile`` (error): it names a profile that is not loaded.
- ``fdm.exceeds_build_volume`` (error): an artefact that ``represents`` a component the
  process produces has a bounding box that fits the build volume in no axis-aligned
  orientation.
- ``fdm.mesh_not_watertight`` (error): such an artefact records ``watertight`` false.
- ``fdm.wall_too_thin`` (warning): the component's ``wall_thickness`` is less than twice
  the nozzle diameter.

Artefact values are a convention between packs (see docs/pack-interface.md):
``bounding_box_x``/``_y``/``_z`` lengths and a ``watertight`` boolean.
"""

from __future__ import annotations

from collections import defaultdict

from vibecreate.core.model.nodes import Artefact, Component, Node, Process
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.model.units import Quantity, check_dimension, ureg
from vibecreate.core.packs.registry import ModelValidator, PropertySpec, ValidatorContext
from vibecreate.core.validation.findings import Finding, error, warning
from vibecreate.packs.fdm.profiles import PrinterProfile, Profiles

PRINT = "fdm.print"
PROFILE_PARAMETER = "printer_profile"
PRINT_PARAMETERS: dict[str, PropertySpec] = {
    PROFILE_PARAMETER: PropertySpec(kind="string", description="printer profile ID"),
    "layer_height": PropertySpec(kind="quantity", dimension="length", required=False),
    "infill_percent": PropertySpec(kind="number", required=False),
}
"""The parameters of an ``fdm.print`` process."""
BOUNDING_BOX = ("bounding_box_x", "bounding_box_y", "bounding_box_z")


def printability(profiles: Profiles) -> ModelValidator:
    """Return the validator, checking against ``profiles``."""

    def validate(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
        findings: list[Finding] = []
        nodes = version.nodes_by_id()
        printers: defaultdict[str, list[tuple[Process, PrinterProfile]]] = defaultdict(list)
        for process in (n for n in version.nodes if isinstance(n, Process)):
            if process.kind != PRINT:
                continue
            profile = _profile(process, profiles, findings)
            if profile is None:
                continue
            for edge in version.edges:
                if edge.type == "produces" and edge.source == process.id:
                    printers[edge.target].append((process, profile))

        for component_id, used in printers.items():
            component = nodes.get(component_id)
            if isinstance(component, Component):
                findings += _wall(component, used)
        for edge in version.edges:
            artefact = nodes.get(edge.source)
            if edge.type == "represents" and isinstance(artefact, Artefact):
                findings += _artefact(artefact, printers.get(edge.target, []), nodes)
        return findings

    return validate


def _profile(
    process: Process, profiles: Profiles, findings: list[Finding]
) -> PrinterProfile | None:
    parameter = process.parameters.get(PROFILE_PARAMETER)
    if parameter is None:
        return None  # reported by core as process.missing_value
    profile = profiles.get(str(parameter.value))
    if profile is None:
        findings.append(
            error(
                "fdm.unknown_profile",
                f"{process.id}: printer profile {parameter.value!r} is not loaded "
                f"(known: {', '.join(sorted(profiles)) or 'none'})",
                process.id,
            )
        )
    return profile


def _mm(quantity: Quantity) -> float:
    return float(quantity.to_pint().to(ureg.mm).magnitude)


def _length(node: Node, name: str) -> Quantity | None:
    parameter = node.parameters.get(name)
    value = parameter.value if parameter else None
    if isinstance(value, Quantity) and check_dimension(value, "length"):
        return value
    return None


def fits(box: tuple[float, float, float], volume: tuple[float, float, float]) -> bool:
    """True if a box fits a volume in some axis-aligned orientation (any axis swap)."""
    return all(b <= v for b, v in zip(sorted(box), sorted(volume), strict=True))


def _artefact(
    artefact: Artefact,
    used: list[tuple[Process, PrinterProfile]],
    nodes: dict[str, Node],
) -> list[Finding]:
    findings: list[Finding] = []
    watertight = artefact.parameters.get("watertight")
    if used and watertight is not None and watertight.value is False:
        findings.append(
            error(
                "fdm.mesh_not_watertight",
                f"{artefact.id} ({artefact.name}) is not a watertight mesh",
                artefact.id,
            )
        )
    sizes = [_length(artefact, name) for name in BOUNDING_BOX]
    if any(s is None for s in sizes):
        return findings
    box = tuple(_mm(s) for s in sizes if s is not None)
    assert len(box) == 3
    for process, profile in used:
        volume = profile.build_volume
        limits = (_mm(volume.x), _mm(volume.y), _mm(volume.z))
        if not fits(box, limits):
            findings.append(
                error(
                    "fdm.exceeds_build_volume",
                    f"{artefact.id} is {_size(box)} mm, which does not fit the "
                    f"{_size(limits)} mm build volume of {profile.name!r} in any orientation",
                    artefact.id,
                    process.id,
                )
            )
    return findings


def _wall(component: Component, used: list[tuple[Process, PrinterProfile]]) -> list[Finding]:
    wall = _length(component, "wall_thickness")
    if wall is None:
        return []
    findings: list[Finding] = []
    for process, profile in used:
        minimum = 2 * _mm(profile.nozzle_diameter)
        if _mm(wall) < minimum:
            findings.append(
                warning(
                    "fdm.wall_too_thin",
                    f"{component.id} wall {wall} is thinner than two nozzle widths "
                    f"({minimum:g} mm on {profile.name!r})",
                    component.id,
                    process.id,
                )
            )
    return findings


def _size(values: tuple[float, ...]) -> str:
    return " x ".join(f"{v:.1f}" for v in values)
