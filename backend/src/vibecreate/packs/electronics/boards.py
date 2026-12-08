"""MCU board definitions: data (JSON files), never code.

A board file lists the GPIOs a design may use and what each can do. Its ID is its file
name without ``.json``; one generic ESP32 dev board ships in ``packs/electronics/boards/``.
Another board is another file.

:func:`gpio_ports` turns a board into the ports of an ``electronics.mcu_board``
component: one ``electrical.gpio`` port per pin, its capabilities as port properties.
:func:`mcu_board` builds the whole component. Other packs (firmware) read the pins
through those port properties and the board's ``firmware_*`` parameters, never through
this module.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from importlib import resources
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from vibecreate.core.model.frozen import FrozenDict
from vibecreate.core.model.nodes import Component, Parameter, Parameters, Port
from vibecreate.core.model.units import Quantity

DEFAULT_BOARD = "esp32_devkit"

GPIO = "electrical.gpio"
"""Port type of a GPIO pin."""
CAPABILITIES = ("digital_out", "pwm", "adc", "input_only", "strapping")
"""Boolean GPIO port properties, as in the board file."""
BOARD_PARAMETER = "board"
"""Parameter of an ``electronics.mcu_board`` component: the board ID."""
FIRMWARE_PARAMETERS = {
    "platform": "firmware_platform",
    "board": "firmware_board",
    "framework": "firmware_framework",
}
"""The board file's ``firmware`` entries and the component parameters they become."""


class Gpio(BaseModel):
    """One usable GPIO pin and its capabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gpio: int
    digital_out: bool
    pwm: bool
    adc: bool
    input_only: bool
    strapping: bool
    note: str | None = None


class FirmwareTarget(BaseModel):
    """How firmware is built for the board (PlatformIO platform, board and framework)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    platform: str
    board: str
    framework: str


class Board(BaseModel):
    """An MCU board as described by its JSON file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    name: str
    logic_level_v: float
    firmware: FirmwareTarget
    gpios: tuple[Gpio, ...]
    excluded_gpios: FrozenDict[str, str] = FrozenDict()

    def gpio(self, number: int) -> Gpio | None:
        """Return the pin with this GPIO number, or None."""
        return next((g for g in self.gpios if g.gpio == number), None)


Boards = FrozenDict[str, Board]


def bundled_boards_dir() -> Path:
    """The folder of board files shipped with the pack."""
    return Path(str(resources.files("vibecreate.packs.electronics").joinpath("boards")))


def load_boards(*folders: Path, include_bundled: bool = True) -> Boards:
    """Load every ``*.json`` board in ``folders`` (after the bundled ones, by default).

    Raises ``ValueError`` naming the file if a board is invalid or its ``id`` is not its
    file name.
    """
    search: Iterable[Path] = (bundled_boards_dir(), *folders) if include_bundled else folders
    boards: dict[str, Board] = {}
    for folder in search:
        for path in sorted(folder.glob("*.json")):
            try:
                board = Board.model_validate(json.loads(path.read_text()))
            except ValueError as exc:
                raise ValueError(f"invalid board file {path}: {exc}") from exc
            if board.id != path.stem:
                raise ValueError(f"invalid board file {path}: id {board.id!r} != file name")
            boards[board.id] = board
    return Boards(boards)


def gpio_port_id(prefix: str, number: int) -> str:
    """The ID of GPIO ``number``'s port on a component whose port IDs start ``prefix``."""
    return f"{prefix}_gpio_{number}"


def gpio_ports(board: Board, prefix: str) -> tuple[Port, ...]:
    """One ``electrical.gpio`` port per usable pin of ``board``."""
    level = Parameter(value=Quantity(value=board.logic_level_v, unit="V"))
    return tuple(
        Port(
            id=gpio_port_id(prefix, g.gpio),
            name=f"GPIO{g.gpio}",
            port_type=GPIO,
            properties=Parameters(
                {
                    "gpio": Parameter(value=g.gpio),
                    **{name: Parameter(value=getattr(g, name)) for name in CAPABILITIES},
                    "logic_level": level,
                }
            ),
        )
        for g in board.gpios
    )


def mcu_board(
    component_id: str,
    name: str,
    board: Board,
    extra_ports: Sequence[Port] = (),
    port_prefix: str | None = None,
) -> Component:
    """An ``electronics.mcu_board`` component with ``board``'s GPIO ports.

    Port IDs are ``<prefix>_gpio_<n>``; the prefix defaults to the component ID with
    ``cmp_`` replaced by ``prt_``. ``extra_ports`` (power, ground, buses) are appended.
    """
    prefix = port_prefix or "prt_" + component_id.removeprefix("cmp_")
    parameters = {BOARD_PARAMETER: Parameter(value=board.id)}
    for key, parameter in FIRMWARE_PARAMETERS.items():
        parameters[parameter] = Parameter(value=getattr(board.firmware, key))
    return Component(
        id=component_id,
        name=name,
        kind="electronics.mcu_board",
        parameters=Parameters(parameters),
        ports=(*gpio_ports(board, prefix), *extra_ports),
    )
