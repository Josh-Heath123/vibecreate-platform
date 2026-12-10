"""Model-level pin checks: strapping pins in use, and ports that disagree with their board.

``electronics.pins`` (a whole-model validator):

- a GPIO port on a ``strapping`` pin that is wired (a connection or a net) gives an
  ``electronics.strapping_pin`` warning: what it is wired to can change how the chip
  boots;
- an ``electronics.mcu_board`` with a ``board`` parameter must name a known board
  (``electronics.unknown_board``), and each of its GPIO ports must be a pin of that
  board with the board's capabilities (``electronics.gpio_not_on_board``,
  ``electronics.gpio_mismatch``), so the model cannot claim a pin can do more than it
  can.
"""

from __future__ import annotations

from collections.abc import Callable

from vibecreate.core.model.nodes import Component
from vibecreate.core.model.project import ProjectVersion
from vibecreate.core.packs.registry import ValidatorContext
from vibecreate.core.validation.findings import Finding, error, warning
from vibecreate.packs.electronics.boards import BOARD_PARAMETER, CAPABILITIES, Boards
from vibecreate.packs.electronics.kinds import GPIO, MCU_BOARD, flag

ModelCheck = Callable[[ProjectVersion, ValidatorContext], list[Finding]]


def pin_checks(boards: Boards) -> ModelCheck:
    """The ``electronics.pins`` validator, checking boards against ``boards``."""

    def pins(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
        return [*_strapping(version, ctx), *_boards(version, ctx, boards)]

    return pins


def _wired_ports(version: ProjectVersion) -> set[str]:
    wired = {p for c in version.connections() for p in (c.port_a, c.port_b)}
    return wired | {p for n in version.nets() for p in n.port_ids}


def _strapping(version: ProjectVersion, ctx: ValidatorContext) -> list[Finding]:
    findings: list[Finding] = []
    for port_id in sorted(_wired_ports(version)):
        owner = ctx.port_owners.get(port_id)
        port = owner.port(port_id) if owner else None
        if owner is None or port is None or port.port_type != GPIO:
            continue
        if port_id in ctx.invalid_ports or not flag(port, "strapping"):
            continue
        findings.append(
            warning(
                "electronics.strapping_pin",
                f"{port.name or port.id} of {owner.id} is a strapping pin: what it is wired "
                "to can change how the board boots",
                owner.id,
                port_ids=(port.id,),
            )
        )
    return findings


def _boards(version: ProjectVersion, ctx: ValidatorContext, boards: Boards) -> list[Finding]:
    findings: list[Finding] = []
    for mcu in (c for c in version.components() if c.kind == MCU_BOARD):
        parameter = mcu.parameters.get(BOARD_PARAMETER)
        if parameter is None:
            continue
        board = boards.get(str(parameter.value))
        if board is None:
            findings.append(
                error(
                    "electronics.unknown_board",
                    f"{mcu.id} names board {parameter.value!r}, which is not defined",
                    mcu.id,
                )
            )
            continue
        findings += _ports_match(mcu, board.id, boards, ctx)
    return findings


def _ports_match(
    mcu: Component, board_id: str, boards: Boards, ctx: ValidatorContext
) -> list[Finding]:
    board = boards[board_id]
    findings: list[Finding] = []
    for port in (p for p in mcu.ports if p.port_type == GPIO and p.id not in ctx.invalid_ports):
        number = port.properties["gpio"].value
        pin = board.gpio(number) if isinstance(number, int) else None
        if pin is None:
            findings.append(
                error(
                    "electronics.gpio_not_on_board",
                    f"{port.id}: GPIO {number} is not a usable pin of {board_id}",
                    mcu.id,
                    port_ids=(port.id,),
                )
            )
            continue
        wrong = [c for c in CAPABILITIES if flag(port, c) != getattr(pin, c)]
        if wrong:
            findings.append(
                error(
                    "electronics.gpio_mismatch",
                    f"{port.id}: {', '.join(wrong)} differ from GPIO {number} of {board_id}",
                    mcu.id,
                    port_ids=(port.id,),
                )
            )
    return findings
