# OrcaSlicer — Ender 3 V3 SE in Klipper-only mode

**English** | [Português brasileiro](README.pt-BR.md)

## Setup

Use these snippets with [Klipper-only mode](../../../docs/Ender3_V3_SE_Klipper_Only.md),
after including `impressao.cfg` in `printer.cfg`. Start from Orca's Ender 3 V3 SE
printer profile, then save a user printer profile with:

| Printer setting | Value |
| --- | --- |
| Start G-code | Contents of `start.gcode` |
| End G-code | Contents of `end.gcode` |
| Pause | `PAUSE` |
| Firmware | Klipper |
| Physical extruders | One, without single-extruder multimaterial |

`ENDER_START_PRINT` heats, homes, loads the `default` bed mesh, draws the prime
line and runs the optional front brush. Do not add another home, temperature
sequence or prime line after it. `ENDER_END_PRINT` turns the heaters off and
presents the print.

For BMCU multicolor printing, use the [BMCU profile](../ender3-v3-se-bmcu/README.md)
instead.
