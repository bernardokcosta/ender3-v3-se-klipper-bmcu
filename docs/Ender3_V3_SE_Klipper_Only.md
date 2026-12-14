# Klipper-only mode (without BMCU)

**English** | [Português brasileiro](pt-BR/Ender3_V3_SE_Klipper_Only.md)

Klipper-only mode drives the stock Ender 3 V3 SE extruder directly. It needs
no BMCU, BMCU-Klipper package, cutter servo, entry switch or purge chute. The
stock screen stays clean: it shows no BMCU label or menu, and **Filament**
offers only heated **Load filament** and **Unload filament**. Each print starts
with the stock Ender prime line at the front-left corner of the bed and, when
the optional front brush is configured, wipes the nozzle before the first layer.

## What changes

| Area | Klipper-only | With BMCU |
| --- | --- | --- |
| Screen dashboard and footer | No BMCU text | Channel and route state |
| **Filament** menu | Load filament / Unload filament | Four channels, unload, purge and guarded reset |
| `ENDER_START_PRINT` | Heats at the front-left corner, draws the prime line, optional brush | Requires one loaded channel and heats over the chute |
| Chute purge, chute wiping and cutter | Not used | Optional, calibrated per installation |
| Nozzle target above 150 °C while idle | Applied immediately | Parks over the chute first when XYZ are homed |
| Bed calibrations from the screen | Bed preheated to 60 °C first | Bed preheated to 60 °C first |

The optional [native Mainsail card](Ender3_V3_SE_Mainsail.md) hides itself
when the BMCU integration is not loaded, so the web dashboard stays clean too.

## New installation

1. Flash the firmware and install the host as described in the
   [hardware and flashing guide](Ender3_V3_SE.md).
2. Copy the template, its modules and the single-color print and front brush
   files into the Mainsail configuration directory. Do not overwrite a
   calibrated `printer.cfg`:

   ```sh
   cp config/printer-creality-ender3-v3-se-gd32f303-2023.cfg \
     ~/printer_data/config/printer.cfg
   cp -r config/ender3-v3-se ~/printer_data/config/
   cp config/ender3-v3-se-validada/impressao.cfg \
     config/ender3-v3-se-validada/bmcu-escova-bico.cfg ~/printer_data/config/
   ```

3. In `printer.cfg`, uncomment `[include impressao.cfg]` and, for the optional
   front brush, `[include bmcu-escova-bico.cfg]`. Keep
   `[include ender3-v3-se/bmcu.cfg]` commented. The brush file keeps its
   historical name, but works without BMCU.
4. Optionally make the mode explicit. Klipper then refuses to start if a
   `[bmcu]` or `[bmcu_ender_integration]` section is still loaded, instead of
   showing a mixed screen:

   ```ini
   [e3v3se_display]
   filament_mode: klipper
   ```

5. Calibrate CR-Touch Z offset and save a `default` bed mesh before the first
   print; `ENDER_START_PRINT` loads that profile.

## Switching an existing BMCU installation

1. Finish or cancel printing. Unload the active channel with
   `UNLOAD_ACTIVE_CHANNEL`, retract the cutter stop and route the spool
   directly to the extruder. Keep a private backup of the configuration.
2. In `printer.cfg`, comment out the BMCU-Klipper include that defines
   `[bmcu]`, the entry switch include (for example `bmcu-switch.cfg`) and the
   integration includes: `[include bmcu-multicor-ender.cfg]`,
   `[include bmcu-controles.cfg]`, `[include bmcu-formacao-ponta.cfg]`,
   `[include bmcu-cortador.cfg]` and `[include bmcu-cortador-servo.cfg]`.
3. Keep `[include ender3-v3-se/macros.cfg]`, `[include impressao.cfg]` and,
   if used, `[include bmcu-escova-bico.cfg]`. Install the matching v2.5.0 host
   so that the brush file can load `[e3v3se_front_brush]`.
4. Set `filament_mode: klipper` as shown above and restart Klipper while idle.
5. To return to BMCU, restore the commented includes, change `filament_mode`
   back to `auto` or `bmcu`, restart and confirm the channel state from the
   screen before loading.

The BMCU-Klipper package can stay installed for a later return. Klipper does
not load it while its `[bmcu]` section is absent.

## Filament on the screen

**Load filament** heats to the current nozzle target when it already allows
extrusion; otherwise it uses the last preheat material selected on the screen
(PLA 200 °C by default). It then feeds 10 mm to grip the filament, 50 mm to
the nozzle and 30 mm of purge, in short checked steps. **Unload filament**
heats the same way, pushes 5 mm, retracts 15 mm quickly to form a tip and
withdraws until the net retraction reaches 100 mm. Click during an operation
to cancel it. Mainsail can run the same sequences with `LOAD_FILAMENT` and
`UNLOAD_FILAMENT`.

These defaults suit the stock direct-drive path. Watch the first load and
unload; adjust `variable_capture_mm`, `variable_melt_mm`, `variable_purge_mm`
and `variable_unload_mm` in `_ENDER_FILAMENT_SETTINGS`
(`config/ender3-v3-se/macros.cfg`) if your path differs. Set
`variable_calibrated: 0` to block filament motion while reviewing them.

## Print start, prime line and front brush

`ENDER_START_PRINT` heats the bed, keeps the nozzle at up to 150 °C while the
bed heats, homes, loads the `default` mesh, moves to X5 Y20 and waits there
for the print temperature. It then draws two prime lines of about 170 mm along
Y, from Y20 to Y190 at X5 and back at X5.6, extruding 15 mm of filament each.
It lifts to Z1 and, if enabled, calls `_ENDER_FRONT_BRUSH MODE=START`
before the first layer. `ENDER_END_PRINT` turns the heaters off and presents
the print; it calls `BMCU_STOP` only when that command exists.

Calibrate and enable the brush with the same
[front brush procedure](Ender3_V3_SE_Configuracao_Validada.md#optional-front-silicone-brush)
used with BMCU. Without the BMCU integration, `[e3v3se_front_brush]` provides
`_ENDER_FRONT_BRUSH`, `BRUSH_TEST` and `CLEAN_NOZZLE` with the same geometry
checks. A failed automatic wipe turns the heaters off.

## OrcaSlicer

Use the [Klipper-only start and end snippets](../profiles/orca/ender3-v3-se-klipper/README.md).
Do not add another prime line after `ENDER_START_PRINT`.

## Calibration and heating

**Calibration → CR-Touch Z offset**, **Bed mesh** and **Screws tilt** first
heat the bed to 60 °C, or keep a higher target already set, then home and
start. The screen shows the heating; a click cancels it before homing. Change `calibration_bed_temp` in `[e3v3se_display]`, or set it to `0`
to disable this preheat.

Manual nozzle targets, including those above 150 °C, are applied without
`G28` in both modes. With BMCU and homed axes, the head still moves over the
chute before heating so that the nozzle does not ooze onto the bed.
