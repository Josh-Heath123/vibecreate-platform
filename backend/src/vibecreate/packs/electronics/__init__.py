"""Electronics capability pack: electrical kinds, port, connection and net types, MCU
boards as data, and pin checks.

``register(registrar, boards)`` registers the kinds and types in :mod:`.kinds` with their
rules, and the ``electronics.pins`` validator (:mod:`.pins`) checking MCU boards against
``boards`` (default: the bundled board files, see :mod:`.boards`).
"""

from vibecreate.core.packs.registry import PackRegistrar
from vibecreate.packs.electronics.boards import (
    DEFAULT_BOARD,
    Board,
    Boards,
    gpio_port_id,
    gpio_ports,
    load_boards,
    mcu_board,
)
from vibecreate.packs.electronics.kinds import register_kinds
from vibecreate.packs.electronics.pins import pin_checks

PACK = "electronics"


def register(registrar: PackRegistrar, boards: Boards | None = None) -> None:
    """Register everything the electronics pack provides."""
    register_kinds(registrar)
    registrar.validator("electronics.pins", pin_checks(load_boards() if boards is None else boards))


__all__ = [
    "DEFAULT_BOARD",
    "PACK",
    "Board",
    "Boards",
    "gpio_port_id",
    "gpio_ports",
    "load_boards",
    "mcu_board",
    "register",
]
