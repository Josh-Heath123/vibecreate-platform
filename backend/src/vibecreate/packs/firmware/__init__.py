"""Firmware capability pack: firmware modules and the PlatformIO generator.

``register(registrar)`` registers the ``firmware.module`` component kind and the
``firmware.platformio`` generator (:mod:`.generator`), which turns the model into a
PlatformIO project (:mod:`.inputs`, :mod:`.sources`, :mod:`.templates`), then compiles
and host-tests it in the firmware sandbox image. The pack reads pins only through port
properties; it never imports the electronics pack.
"""

from vibecreate.core.packs.registry import PackRegistrar, PropertySpec
from vibecreate.packs.firmware.generator import FIRMWARE_IMAGE, GENERATOR, NAME, make_generator
from vibecreate.packs.firmware.inputs import MODULE

PACK = "firmware"


def register(registrar: PackRegistrar) -> None:
    """Register everything the firmware pack provides."""
    registrar.component_kind(
        MODULE,
        {
            "log_interval": PropertySpec(
                kind="quantity",
                dimension="time",
                required=False,
                description="period of the automatic report over serial",
            )
        },
        description="Firmware for an MCU, generated from the model",
    )
    registrar.generator(NAME, GENERATOR)


__all__ = ["FIRMWARE_IMAGE", "MODULE", "NAME", "PACK", "make_generator", "register"]
