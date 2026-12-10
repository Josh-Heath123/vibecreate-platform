# ADR-0011: Range-valued parameters and commanded ranges

Status: accepted (2026-12-10). Model v0.3. Answers TASK-0005 open question 4.

## Context
R3's pan requirement ("pan across 20° to 160°") had no value in the design to be about.
TASK-0005 worked around it with a `rest_angle` parameter as the requirement subject, and
the firmware generator read the clamp limits from the requirement's target. That makes
the firmware follow the need rather than the design, and `rest_angle` means nothing. The
same gap appears elsewhere: a linear axis's travel, a supply's input voltage range, a
sensor's measuring range, a motor driver's commanded speed range.

## Decision
1. **New Parameter value type `QuantityRange`**: `min` and `max` Quantities, both
   required, same dimension, `min <= max` compared through pint. JSON:
   `{"min": {"value": .., "unit": ..}, "max": {...}}`. Property specs gain kind `range`
   with a dimension. Invalid range: `parameter.range_invalid` (error).
   Reuse the requirement-target Range type if one exists, with both bounds required when
   used as a value.
2. **A commanded range is a port property.** The input that receives a command declares
   it, for example `command_range` (range of Angle) on a servo's PWM signal input. It is
   the design value: what the part will be driven across. The name is a pack convention
   registered on the port type, never known to core.
3. **Requirements can be about a range.** A requirement's subject may point at a
   range-valued property. Evaluation:
   - Range target: met when the subject range lies inside it (subject min >= target min if
     set, subject max <= target max if set).
   - Comparison target: `lt`/`le` compare the subject's max, `gt`/`ge` its min, `eq`
     requires min == max == target.
   Dimension mismatch stays an error; unmet stays a `requirement.unmet` warning.
4. **Generators follow the design, requirements check it.** Firmware limits come from the
   commanded range on the driven port, not from a requirement target. Changing only the
   requirement changes no generated file; it can produce a warning.

## Consequences
- R3's `rest_angle` workaround is removed; its pan and tilt requirements take the servos'
  `command_range` as subject.
- `diff`/`describe` render ranges as `20 deg..160 deg` (the abbreviated unit text every quantity uses).
- Change impact treats a range like any port property (it can be named in
  `coupled_properties`).
- ADR-0010 relies on this type for travel ranges.
