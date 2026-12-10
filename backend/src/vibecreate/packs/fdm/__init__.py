"""FDM 3D-printing capability pack: printer profiles and printability checks.

``register(registrar, profiles)`` registers the ``fdm.print`` process kind and the
``fdm.printability`` validator. A print process chooses its printer with the required
``printer_profile`` parameter (a profile ID, see :mod:`.profiles`); ``layer_height`` and
``infill_percent`` are optional.
"""

from vibecreate.core.packs.registry import PackRegistrar
from vibecreate.packs.fdm.printability import (
    PRINT,
    PRINT_PARAMETERS,
    PROFILE_PARAMETER,
    printability,
)
from vibecreate.packs.fdm.profiles import (
    DEFAULT_PROFILE,
    PrinterProfile,
    Profiles,
    load_profiles,
)

PACK = "fdm"


def register(registrar: PackRegistrar, profiles: Profiles | None = None) -> None:
    """Register the pack, checking against ``profiles`` (default: the bundled examples)."""
    loaded = load_profiles() if profiles is None else profiles
    registrar.process_kind(PRINT, PRINT_PARAMETERS, description="Printed on an FDM printer")
    registrar.validator("fdm.printability", printability(loaded))


__all__ = [
    "DEFAULT_PROFILE",
    "PACK",
    "PRINT",
    "PROFILE_PARAMETER",
    "PrinterProfile",
    "Profiles",
    "load_profiles",
    "register",
]
