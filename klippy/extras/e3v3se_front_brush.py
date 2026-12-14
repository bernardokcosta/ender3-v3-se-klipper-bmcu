# Optional front nozzle brush for the Ender 3 V3 SE
#
# Copyright (C) 2026 Bernardo Costa
#
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# The same sequence serves two installations:
# - Klipper-only: [e3v3se_front_brush] registers _ENDER_FRONT_BRUSH.
# - BMCU: the BMCU integration registers the command and supplies its own
#   busy, cutter and feeder checks through the owner hooks used below.
import logging

SETTINGS = 'gcode_macro _NOZZLE_BRUSH_SETTINGS'
START_MACROS = ('gcode_macro ENDER_START_PRINT',
                'gcode_macro ENDER_START_MULTICOLOR')
MODES = ('ARM', 'START', 'MANUAL', 'TEST')


class _NoCriticalSection:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def start_allowed(owner, mode, stats, sd, paused):
    """Authorize at most one automatic wipe per job, after the purge."""
    if (sd is None or sd.current_file is None or not sd.is_cmd_from_sd()
            or not any(getattr(owner.printer.lookup_object(name, None),
                               'in_script', False)
                       for name in START_MACROS)):
        return False
    position = sd.get_file_position()
    initial_phase = (
        stats['state'] == 'printing' and not paused
        and not sd.must_pause_work
        and stats['info']['current_layer'] in (None, 0))
    if mode == 'ARM':
        if (initial_phase and owner.front_brush_job is not sd.current_file
                and not stats.get('has_extruded', True)):
            # Both hooks must occur on the same SD line, before and after
            # the initial purge, and can authorize only one wipe per job.
            owner.front_brush_job = sd.current_file
            owner.front_brush_start_position = position
        return False
    if (owner.front_brush_job is not sd.current_file
            or owner.front_brush_start_position != position):
        return False
    owner.front_brush_start_position = None
    return initial_phase


def validate_path(gcmd, head, settings, mode, can_extrude, eventtime):
    if mode != 'TEST' and not can_extrude:
        raise gcmd.error('Heat the nozzle to printing temperature first.')
    status = head.get_status(eventtime)
    if not all(axis in status['homed_axes'] for axis in 'xyz'):
        raise gcmd.error('Home XYZ before using the front brush.')
    lo, hi = status['axis_minimum'], status['axis_maximum']
    for name, axis in (('start_x', 0), ('start_y', 1), ('end_x', 0),
                       ('end_y', 1), ('wipe_z', 2), ('travel_z', 2)):
        value = settings.get(name)
        if not (type(value) in (int, float) and lo[axis] <= value <= hi[axis]):
            raise gcmd.error('Measure %s within the machine limits.' % name)
    start = settings['start_x'], settings['start_y']
    end = settings['end_x'], settings['end_y']
    wipe_z = settings['wipe_z']
    travel_z = settings['travel_z']
    wipes = settings.get('wipes')
    if start == end or travel_z <= wipe_z:
        raise gcmd.error(
            'Set distinct brush endpoints and a Z above the brush.')
    if type(wipes) is not int or not 1 <= wipes <= 20:
        raise gcmd.error('Set the number of brush round trips to 1-20.')
    origin = head.get_position()[:3]
    travel_z = max(travel_z, origin[2])
    if travel_z > hi[2]:
        raise gcmd.error('Front brush travel exceeds the upper Z limit.')
    return origin, start, end, wipe_z, travel_z, wipes


def move(head, path, mode):
    origin, start, end, wipe_z, travel_z, wipes = path
    # Physical moves bypass G92, offsets, M220 and the bed mesh.
    head.manual_move((None, None, travel_z), 5)
    head.manual_move(start, 20)
    if mode != 'TEST':
        head.manual_move((None, None, wipe_z), 5)
    for _ in range(wipes):
        head.manual_move(end, 10)
        head.manual_move(start, 10)
    head.manual_move((None, None, travel_z), 5)
    head.manual_move(origin[:2], 20)
    if mode == 'START':
        head.manual_move((None, None, origin[2]), 5)
    head.wait_moves()


def run(owner, gcmd):
    """Run one brush request using the owner's state and safety hooks.

    The owner provides printer, gcode, reactor, front_brush_job,
    front_brush_start_position, front_brush_cleanup and the methods
    front_brush_path(), front_brush_print_context() and
    front_brush_critical_section().
    """
    mode = gcmd.get('MODE', '').upper()
    if mode not in MODES:
        raise gcmd.error('Invalid front brush mode.')
    automatic = mode in ('ARM', 'START')
    printer = owner.printer
    macro = printer.lookup_object(SETTINGS, None)
    if macro is None:
        if automatic:
            return
        raise gcmd.error('Include bmcu-escova-bico.cfg first.')
    eventtime = owner.reactor.monotonic()
    settings = macro.get_status(eventtime)
    if automatic and settings.get('clean_on_start') != 1:
        return
    stats = printer.lookup_object('print_stats').get_status(eventtime)
    sd = printer.lookup_object('virtual_sdcard', None)
    pause = printer.lookup_object('pause_resume', None)
    paused = stats['state'] == 'paused' or (
        pause is not None and pause.is_paused)
    if automatic:
        if not start_allowed(owner, mode, stats, sd, paused):
            return
    elif (paused or stats['state'] == 'printing' or (sd and sd.is_active())
          or owner.front_brush_print_context()):
        raise gcmd.error('Finish the print before using the front brush.')
    elif gcmd.get_int('CONFIRM', 0) != 1:
        raise gcmd.error(
            'Clear the bed and verify the path, then use CONFIRM=1.')

    try:
        with owner.front_brush_critical_section():
            head = printer.lookup_object('toolhead')
            try:
                path = owner.front_brush_path(
                    gcmd, head, settings, mode, owner.reactor.monotonic())
            except owner.gcode.error as error:
                if not automatic:
                    raise
                gcmd.respond_info('Front brush skipped: %s' % error)
                return
            move(head, path, mode)
    except Exception:
        if automatic:
            # Leave the motion critical section before stopping devices.
            for command in owner.front_brush_cleanup:
                try:
                    owner.gcode.run_script_from_command(command)
                except Exception:
                    logging.exception('Front brush cleanup: %s', command)
        raise


class E3V3SEFrontBrush:
    """Klipper-only owner of _ENDER_FRONT_BRUSH."""
    front_brush_cleanup = ('TURN_OFF_HEATERS',)

    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self.front_brush_job = None
        self.front_brush_start_position = None
        # With BMCU, the integration owns this command and its extra checks.
        self.active = not config.has_section('bmcu_ender_integration')
        if self.active:
            self.gcode.register_command(
                '_ENDER_FRONT_BRUSH', self.cmd_ENDER_FRONT_BRUSH,
                desc='Wipe the nozzle on the optional front brush')

    def front_brush_print_context(self):
        return False

    def front_brush_critical_section(self):
        return _NoCriticalSection()

    def front_brush_path(self, gcmd, head, settings, mode, eventtime):
        display = self.printer.lookup_object('e3v3se_display', None)
        busy = getattr(display, 'is_operation_busy', None)
        if busy is not None and busy():
            raise gcmd.error('Wait for the filament operation to finish.')
        extruder = self.printer.lookup_object('extruder')
        return validate_path(gcmd, head, settings, mode,
                             extruder.get_status(eventtime)['can_extrude'],
                             eventtime)

    def cmd_ENDER_FRONT_BRUSH(self, gcmd):
        try:
            run(self, gcmd)
        except self.gcode.error:
            raise
        except Exception as error:
            # Motion errors must not escalate into a host shutdown.
            logging.exception('Front brush failed')
            raise gcmd.error(str(error))

    def get_status(self, eventtime):
        return {'active': self.active}


def load_config(config):
    return E3V3SEFrontBrush(config)
