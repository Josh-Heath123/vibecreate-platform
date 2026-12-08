"""Mechanical capability pack: boards, printed parts, fasteners and the enclosure generator.

``register(registrar)`` registers the component kinds, port and connection types and
compatibility rules in :mod:`.kinds` and the ``mechanical.enclosure`` generator in
:mod:`.enclosure`.
"""

from vibecreate.core.packs.registry import PackRegistrar
from vibecreate.packs.mechanical import enclosure
from vibecreate.packs.mechanical.kinds import register_kinds

PACK = "mechanical"


def register(registrar: PackRegistrar) -> None:
    """Register everything the mechanical pack provides."""
    register_kinds(registrar)
    registrar.generator(enclosure.NAME, enclosure.GENERATOR)


__all__ = ["PACK", "register"]
