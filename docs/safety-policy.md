# Safety policy

Status: accepted. Implemented in `packs/safety` as validators. Prompts may repeat these
rules but are never the enforcement mechanism.

## Voltage envelope

- MVP designs are limited to 24 V DC or less, supplied by USB or a certified plug-in
  power adapter. The adapter is treated as a purchased, certified component.
- Any net above 24 V DC, any AC mains connection, or any fixed wiring to a building's
  electrical installation is **blocked**. VibeCreate explains that this requires a
  qualified, registered electrician (in South Africa, a registered electrician who
  issues a Certificate of Compliance).

## Flagged for professional review (warn, do not block)

- Lithium battery charging or packs above a single cell.
- Heating elements, high-current loads (above 5 A), or motors above 50 W.
- Load-bearing parts where failure could injure someone (climbing, lifting people,
  overhead mounting of heavy items).
- Anything worn on the body, used with food, or used with children.

## Always present in guides

- Power-off before wiring; multimeter checks of supply voltage and polarity before
  connecting electronics.
- Pinch and entanglement warnings for moving mechanisms.
- Print material limits (for example PLA softens near 55-60 C).

## Statuses

No artefact may be shown as "Auto-checked" unless every safety validator passed.
VibeCreate never states or implies that an unverified design is safe.
