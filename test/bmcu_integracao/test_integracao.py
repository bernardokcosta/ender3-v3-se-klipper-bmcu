import ast
import configparser
import importlib.util
import json
import math
import re
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).parent / 'fixtures'
NATIVE_MANAGER = (BASE / 'manager_original.txt').read_text() + '\n' + (
    BASE / 'unload_original.txt'
).read_text()


def import_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for name in ('integration_test', 'integration_test.bmcu_core'):
    package = types.ModuleType(name)
    package.__path__ = []
    sys.modules[name] = package
release = types.ModuleType('integration_test.bmcu_core.release')
release.PACKAGE_VERSION = '1.1.2'
release.REQUIRED_FIRMWARE = (1, 0, 4)
release.REQUIRED_FIRMWARE_TEXT = '1.0.4'
sys.modules[release.__name__] = release
protocol = import_module(
    'integration_test.bmcu_core.protocol', BASE / 'protocolo_original.py'
)
protocol.ROUTE_EMPTY = 0
protocol.ROUTE_LOADED = 1
protocol.ROUTE_UNCERTAIN = 2
import_module(
    'integration_test.bmcu_english_api',
    ROOT / 'integrations/bmcu/bmcu_english_api.py',
)
import_module(
    'integration_test.bmcu_cutter_settings',
    ROOT / 'integrations/bmcu/bmcu_cutter_settings.py',
)
import_module(
    'integration_test.bmcu_cortador_ender',
    ROOT / 'integrations/bmcu/bmcu_cortador_ender.py',
)
import_module(
    'integration_test.bmcu_ender_panel',
    ROOT / 'integrations/bmcu/bmcu_ender_panel.py',
)
import_module(
    'integration_test.e3v3se_front_brush',
    ROOT / 'klippy/extras/e3v3se_front_brush.py',
)
module = import_module(
    'integration_test.bmcu_ender_integration',
    ROOT / 'integrations/bmcu/bmcu_ender_integration.py',
)
sys.path.insert(0, str(ROOT / 'scripts/ender3-v3-se'))
installer = import_module(
    'instalador', ROOT / 'scripts/ender3-v3-se/instalar_multicor_bmcu.py'
)


class Gcmd:
    def __init__(self, **params):
        self.params = params
        self.messages = []

    def get(self, name, default=None):
        return self.params.get(name, default)

    def get_int(self, name, default=None, **limits):
        value = int(self.params.get(name, default))
        if (
            'minval' in limits
            and value < limits['minval']
            or 'maxval' in limits
            and value > limits['maxval']
        ):
            raise RuntimeError('Value outside the allowed range.')
        return value

    def get_command_parameters(self):
        return self.params

    def error(self, message):
        return RuntimeError(message)

    def respond_info(self, message):
        self.messages.append(message)


class TestBench:
    def __init__(self):
        self.timeout = 0.0
        self.critical_depth = 0
        self.commands = []
        self.head_moves = []
        self.head_waits = 0
        self.policies = []
        self.present = True
        self.reverse = 0
        self.switch_distance = 66
        self.stuck = False
        self.restart = False
        self.position = [100.0, 110.0, 5.0, 0.0]
        self.e = 0.0
        self.encoder_channel = 3
        self.actuators = []
        self.handlers = {}
        self.reactor = types.SimpleNamespace(
            monotonic=lambda: self.timeout, pause=self.pause
        )
        self.device = types.SimpleNamespace(
            name='bmcu0',
            ready=True,
            firmware_compatible=True,
            connected=True,
            runtime_configured=True,
            status_reconciled=True,
            suspended=False,
            status={
                'now_channel': 255,
                'motion': [0, 0, 0, 0],
                'present': [False, True, False, True],
                'session_id': 3,
                'meters': [0, 0, 0, 0.170],
                'buffer_pct': [50, 50, 50, 50],
                'motor_pwm': [0, 0, 0, 0],
            },
            refresh=self.refresh,
            stop_all=self.stop,
            set_motion=self.motion,
        )
        self.endpoint = types.SimpleNamespace(
            name='extruder',
            sensor_status=self.sensor,
            _ender_load_context=('bmcu0', 3),
        )
        self.bmcu = types.SimpleNamespace(
            devices=[self.device],
            devices_by_name={'bmcu0': self.device},
            endpoints={'extruder': self.endpoint},
            active_operations={'bmcu0': {'phase': 'TOOLHEAD_PREPARATION'}},
            print_map_active=False,
            print_tools={},
            _endpoint_for_channel=lambda *args: self.endpoint,
            printer_critical_section=self.critical,
            _send_device_runtime_config=self.policy,
            get_status=lambda t: {'loaded_tool': 2},
        )
        self.toolhead = types.SimpleNamespace(
            get_position=lambda: self.position,
            get_status=lambda t: {
                'homed_axes': 'xyz',
                'axis_minimum': [-8, 0, 0],
                'axis_maximum': [230, 230, 250],
            },
            manual_move=self.move_head,
            wait_moves=self.wait_head,
        )
        self.extruder = types.SimpleNamespace(
            max_e_dist=5.0, get_status=lambda t: {'can_extrude': True}
        )
        self.gcode = types.SimpleNamespace(
            run_script_from_command=self.execute,
            register_command=self.register,
            respond_info=lambda msg: None,
        )
        self.gcode_move = types.SimpleNamespace(
            get_status=lambda t: {'gcode_position': list(self.position)}
        )
        self.printer = types.SimpleNamespace(
            lookup_object=self.lookup, config_error=RuntimeError
        )
        self.obj = module.EnderIntegration.__new__(module.EnderIntegration)
        values = dict(
            printer=self.printer,
            bmcu=self.bmcu,
            gcode=self.gcode,
            reactor=self.reactor,
            device='bmcu0',
            destination='extruder',
            capture=20.0,
            capture_speed=180.0,
            advance=80.0,
            purge_distance=70.0,
            pullback=55.0,
            advance_speed=120.0,
            pullback_speed=600.0,
            unload_buffer_limit=70.0,
            unload_buffer_resume=65.0,
            unload_buffer_timeout=3.0,
            unload_progress_timeout=3.0,
            unload_step=1.0,
            unload_slack=2.0,
            timeout=60,
            purge_x=-6.0,
            wipe_x=-4.0,
            wipe_speed=600.0,
            purge_travel_speed=1200.0,
            preheat_park_threshold=150.0,
            purge_y=123.0,
            z_lift=2.0,
            wipe_passes=3,
            temporary_pullbacks={},
        )
        self.obj.__dict__.update(values)
        self.obj.cortador = module.CortadorEnder(self.obj)
        self.obj.measurement = types.SimpleNamespace(
            _capturar_extrusora_primeiro=self.capture
        )

    def lookup(self, name, default=None):
        return {
            'toolhead': self.toolhead,
            'extruder': self.extruder,
            'gcode_move': self.gcode_move,
        }.get(name, default)

    def pause(self, timeout):
        self.timeout = timeout

    def move_head(self, coordinates, speed):
        self.head_moves.append((len(self.commands), list(coordinates), speed))
        for axis, value in enumerate(coordinates):
            if value is not None:
                self.position[axis] = value

    def wait_head(self):
        self.head_waits += 1

    @contextmanager
    def critical(self, name):
        self.critical_depth += 1
        try:
            yield
        finally:
            self.critical_depth -= 1

    def uart(self):
        assert self.critical_depth == 0, (
            'UART em seção crítica de ' 'movimento'
        )

    def refresh(self):
        self.uart()
        if self.restart and self.reverse >= 4:
            self.device.status['session_id'] += 1

    def stop(self):
        self.uart()
        self.actuators.append('parar')
        self.device.status['motion'] = [0] * 4
        self.device.status['now_channel'] = 255

    def motion(self, channel, mode):
        self.uart()
        self.actuators.append(mode)
        self.device.status['motion'][channel] = mode
        self.device.status['now_channel'] = channel
        self.encoder_channel = channel
        if mode == protocol.MOTION_BEFORE_PULL_BACK:
            self.bmcu.active_operations[self.device.name] = {
                'phase': 'CUT_OR_FORM'
            }

    def policy(self, device, channel_retract_override=None):
        self.uart()
        self.policies.append(channel_retract_override)

    def sensor(self, role):
        return {
            'enabled': False,
            'filament_detected': self.present
            and (self.stuck or self.reverse < self.switch_distance),
        }

    def capture(
        self, device, destination, channel, mm, f, sensor_gerenciado=False
    ):
        assert sensor_gerenciado is True
        assert destination.sensor_status('entry_sensor')['enabled'] is False
        self.encoder_channel = channel
        self.e += mm
        device.status['meters'][channel] += mm / 1000

    def execute(self, text):
        self.commands.append(text)
        for line in text.splitlines():
            if not line.startswith('G1 '):
                continue
            params = dict(
                (k, float(v))
                for k, v in re.findall(r'([XYZEF])([-+0-9.]+)', line)
            )
            for axis, index in zip('XYZ', range(3)):
                if axis in params:
                    self.position[index] = params[axis]
            if 'E' in params:
                mm = params['E']
                assert abs(mm) <= self.extruder.max_e_dist + 1e-8
                self.e += mm
                self.timeout += abs(mm) / params['F'] * 60
                self.reverse = max(0, -self.e)
                self.device.status['meters'][self.encoder_channel] += mm / 1000

    def register(self, name, handler):
        previous = self.handlers.pop(name, None)
        if handler is not None:
            self.handlers[name] = handler
        return previous


class FrontBrushTests(unittest.TestCase):
    def setUp(self):
        self.bench = TestBench()
        self.bench.obj.manual_operation = None
        self.bench.obj.front_brush_job = None
        self.bench.obj.front_brush_start_position = None
        self.bench.bmcu.active_operations.clear()
        self.bench.bmcu.print_plan_open = False
        self.bench.gcode.error = RuntimeError
        self.settings = dict(
            clean_on_start=0, start_x=30.0, start_y=2.0,
            end_x=45.0, end_y=2.0, wipe_z=1.5, travel_z=12.0, wipes=2,
        )
        self.state = 'standby'
        self.layer = 0
        self.has_extruded = False
        self.file_position = 120
        self.sd_active = False
        self.from_sd = False
        self.pause = types.SimpleNamespace(is_paused=False)
        self.sd = types.SimpleNamespace(
            is_active=lambda: self.sd_active,
            is_cmd_from_sd=lambda: self.from_sd,
            get_file_position=lambda: self.file_position,
            current_file=object(),
            must_pause_work=False,
        )
        self.objects = {
            'gcode_macro _NOZZLE_BRUSH_SETTINGS': types.SimpleNamespace(
                get_status=lambda _: self.settings,
            ),
            'print_stats': types.SimpleNamespace(
                get_status=lambda _: {
                    'state': self.state, 'info': {'current_layer': self.layer},
                    'has_extruded': self.has_extruded,
                },
            ),
            'virtual_sdcard': self.sd,
            'pause_resume': self.pause,
        }
        self.bench.printer.lookup_object = lambda name, default=None: (
            self.objects.get(name, self.bench.lookup(name, default))
        )

    def test_start_without_an_enabled_brush_does_not_move(self):
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.objects.pop('gcode_macro _NOZZLE_BRUSH_SETTINGS')
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)

    def begin_sd_start(self, macro='ENDER_START_MULTICOLOR'):
        self.settings['clean_on_start'] = 1
        self.state = 'printing'
        self.sd_active = self.from_sd = True
        self.sd.current_file = object()
        self.objects['gcode_macro ' + macro] = (
            types.SimpleNamespace(in_script=True)
        )

    def test_both_print_starts_restore_physical_xyz_after_wiping(self):
        for macro in ('ENDER_START_PRINT', 'ENDER_START_MULTICOLOR'):
            with self.subTest(macro=macro):
                self.begin_sd_start(macro)
                self.bench.head_moves.clear()
                self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
                self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
                self.assertEqual(self.bench.position, [100, 110, 5, 0])
                self.assertEqual(
                    [move[1] for move in self.bench.head_moves],
                    [[None, None, 12], [30, 2], [None, None, 1.5],
                     [45, 2], [30, 2], [45, 2], [30, 2],
                     [None, None, 12], [100, 110], [None, None, 5]],
                )
                self.assertFalse(self.bench.commands)
                self.objects.pop('gcode_macro ' + macro)

    def test_manual_and_test_are_blocked_during_print_or_pause(self):
        for state, active, paused in (
            ('printing', True, False),
            ('standby', True, False),
            ('printing', True, True),
            ('paused', False, True),
        ):
            self.state, self.sd_active, self.pause.is_paused = (
                state, active, paused
            )
            for mode in ('MANUAL', 'TEST'):
                with self.subTest(state=state, mode=mode, paused=paused):
                    with self.assertRaisesRegex(
                        RuntimeError, 'Finish the print'
                    ):
                        self.bench.obj.clean_front_brush(
                            Gcmd(MODE=mode, CONFIRM=1, FORCE=1)
                        )
        self.assertFalse(self.bench.head_moves)

    def test_start_skips_after_the_initial_change_pauses(self):
        self.begin_sd_start()
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.pause.is_paused = True
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.pause.is_paused = False
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)

    def test_start_requires_same_sd_line_and_only_wipes_once_per_file(self):
        self.begin_sd_start()
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.file_position += 1
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)
        self.file_position -= 1
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertTrue(self.bench.head_moves)
        self.bench.head_moves.clear()
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)

    def test_start_cannot_arm_mid_job_with_or_without_layer_info(self):
        for layer, extruded in ((3, False), (None, True)):
            with self.subTest(layer=layer, extruded=extruded):
                self.begin_sd_start()
                self.layer, self.has_extruded = layer, extruded
                self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
                self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)

    def test_start_cannot_arm_after_zero_net_extrusion_or_resume(self):
        move_class = import_module(
            'brush_test_gcode_move', ROOT / 'klippy/extras/gcode_move.py'
        ).GCodeMove
        stats_class = import_module(
            'brush_test_print_stats', ROOT / 'klippy/extras/print_stats.py'
        ).PrintStats
        printer = types.SimpleNamespace(
            register_event_handler=lambda *args: None,
            lookup_object=lambda _: types.SimpleNamespace(
                register_command=lambda *args, **kwargs: None,
                Coord=lambda values: types.SimpleNamespace(e=values[3]),
            ),
            get_reactor=lambda: self.bench.reactor,
            load_object=lambda *args: self.gcode_move,
        )
        config = types.SimpleNamespace(get_printer=lambda: printer)
        self.gcode_move = move_class(config)
        self.gcode_move.move_with_transform = lambda *args: None
        stats = stats_class(config)
        self.begin_sd_start()
        self.objects['print_stats'] = stats
        stats.note_start()
        self.assertFalse(stats.get_status(0)['has_extruded'])
        self.gcode_move.cmd_G1(Gcmd(E='1'))
        self.gcode_move.cmd_G1(Gcmd(E='0'))
        status = stats.get_status(0)
        self.assertEqual(status['filament_used'], 0)
        self.assertTrue(status['has_extruded'])
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)
        stats.note_error('Transient print error')
        stats.note_start()
        self.assertTrue(stats.get_status(0)['has_extruded'])
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)
        self.begin_sd_start()
        stats.set_current_file('new-print.gcode')
        stats.note_start()
        self.assertFalse(stats.get_status(0)['has_extruded'])

    def test_start_consumes_permission_when_sd_pause_is_pending(self):
        sd_class = import_module(
            'brush_test_virtual_sd', ROOT / 'klippy/extras/virtual_sdcard.py'
        ).VirtualSD
        self.begin_sd_start()
        sd = sd_class.__new__(sd_class)
        sd.current_file = self.sd.current_file
        sd.work_timer = sd.cmd_from_sd = True
        sd.next_file_position = self.file_position
        sd.must_pause_work = False
        self.objects['virtual_sdcard'] = sd
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        sd.cmd_M25(Gcmd())
        self.assertTrue(sd.must_pause_work)
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        sd.must_pause_work = False
        self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertFalse(self.bench.head_moves)

    def test_invalid_start_geometry_skips_optional_wipe(self):
        self.begin_sd_start()
        self.settings['end_x'] = None
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        command = Gcmd(MODE='START')
        self.bench.obj.clean_front_brush(command)
        self.assertIn('Front brush skipped: Measure end_x', command.messages[0])
        self.assertFalse(self.bench.head_moves)
        self.assertFalse(self.bench.commands)

    def test_start_motion_error_turns_off_heaters_and_stops_bmcu(self):
        self.begin_sd_start()
        self.bench.obj.clean_front_brush(Gcmd(MODE='ARM'))
        with patch.object(self.bench.toolhead, 'manual_move',
                          side_effect=RuntimeError('Move failed')):
            with self.assertRaisesRegex(RuntimeError, 'Move failed'):
                self.bench.obj.clean_front_brush(Gcmd(MODE='START'))
        self.assertEqual(self.bench.commands, ['TURN_OFF_HEATERS', 'BMCU_STOP'])

    def test_cold_test_stays_at_or_above_initial_z_without_contact(self):
        self.bench.position[2] = 249
        self.bench.extruder.get_status = lambda _: {'can_extrude': False}
        with self.assertRaisesRegex(RuntimeError, 'Heat the nozzle'):
            self.bench.obj.clean_front_brush(Gcmd(MODE='MANUAL', CONFIRM=1))
        self.bench.obj.clean_front_brush(Gcmd(MODE='TEST', CONFIRM=1))
        self.assertEqual(self.bench.position, [100, 110, 249, 0])
        self.assertEqual(
            [move[1][2] for move in self.bench.head_moves if len(move[1]) == 3],
            [249, 249],
        )

    def test_bad_geometry_is_rejected_before_motion(self):
        for name, value in (
            ('start_x', None), ('end_y', -1), ('wipe_z', math.nan),
            ('travel_z', 1), ('travel_z', 251), ('wipes', 21),
        ):
            with self.subTest(name=name, value=value):
                with patch.dict(self.settings, {name: value}):
                    with self.assertRaises(RuntimeError):
                        self.bench.obj.clean_front_brush(
                            Gcmd(MODE='TEST', CONFIRM=1)
                        )
        self.assertFalse(self.bench.head_moves)


class IntegrationTests(unittest.TestCase):
    def test_installer_accepts_another_device_uid(self):
        status = {
            'webhooks': {'state': 'ready'},
            'print_stats': {'state': 'standby'},
            'filament_switch_sensor bmcu_entry': {'filament_detected': False},
            'bmcu': {
                'package_version': '1.1.2',
                'active_operations': {},
                'print_plan_open': False,
                'print_map_active': False,
                'prestaged': {},
                'devices': [
                    {
                        'name': 'bmcu0',
                        'uid': 'SYNTHETIC_DEVICE',
                        'ready': True,
                        'firmware_compatible': True,
                        'loaded_channels': [],
                        'uncertain_channels': [],
                    }
                ],
            },
        }
        with patch.object(
            installer, 'query_object', side_effect=status.__getitem__
        ):
            installer.check_printer()

    def test_measurement_module_keeps_existing_commands(self):
        measurement_module = import_module(
            'integration_test.bmcu_measurement',
            ROOT / 'integrations/bmcu/bmcu_measurement.py',
        )
        commands = {}
        gcode = types.SimpleNamespace(
            register_command=lambda name, handler, **kwargs: commands.update(
                {name: handler}
            )
        )
        manager = types.SimpleNamespace(gcode=gcode)
        printer = types.SimpleNamespace(
            load_object=lambda config, name: manager
        )
        config = types.SimpleNamespace(get_printer=lambda: printer)
        measurement = measurement_module.load_config(config)
        self.assertEqual(
            set(commands),
            {
                'BMCU_MEASURE_ARRIVAL',
                'BMCU_TEST_EXTRUSION',
                'BMCU_EXTRUSION_LIMITS',
                'BMCU_UNLOAD_TO_SENSOR',
            },
        )
        self.assertIsInstance(
            measurement.assisted_unload, measurement_module.AssistedUnload
        )

    def test_public_templates_do_not_bind_a_personal_device(self):
        start = (
            ROOT / 'profiles/orca/ender3-v3-se-bmcu/start.gcode'
        ).read_text()
        self.assertIn('UID=YOUR_BMCU_UID', start)
        self.assertNotRegex(start, r'UID=[A-Fa-f0-9]{16,}')
        self.assertNotIn('BMCU_SET_FILAMENT ', installer.CONFIGURATION)
        self.assertFalse(list((ROOT / 'machines').rglob('*')))

    def test_load_with_managed_sensor_and_move_limits(self):
        b = TestBench()
        b.obj.load(Gcmd(ENDPOINT='extruder'))
        self.assertAlmostEqual(b.e, 170)
        self.assertEqual(b.device.status['motion'][3], protocol.MOTION_ON_USE)
        self.assertEqual(b.position[0], -4)
        self.assertEqual(b.critical_depth, 0)

    def test_nozzle_feed_does_not_resend_unchanged_assistance_per_chunk(self):
        b = TestBench()
        snapshots = []
        refresh = b.device.refresh

        def observed():
            refresh()
            snapshots.append(b.e)

        b.device.refresh = observed
        b.obj.load(Gcmd())
        self.assertEqual(2, b.actuators.count(protocol.MOTION_ON_USE))
        for position in range(20, 100, 10):
            self.assertIn(position, snapshots)
        self.assertAlmostEqual(170.0, b.e)
        self.assertEqual(protocol.MOTION_ON_USE, b.device.status['motion'][3])

    def test_lost_nozzle_feed_assistance_aborts_instead_of_restarting_it(self):
        for failed_at in (30.0, 100.0):
            with self.subTest(failed_at=failed_at):
                b = TestBench()
                execute = b.gcode.run_script_from_command

                def interrupted(text):
                    execute(text)
                    if text.startswith('G1 E') and b.e >= failed_at:
                        b.device.status['motion'][3] = protocol.MOTION_IDLE

                b.gcode.run_script_from_command = interrupted
                gcmd = Gcmd()
                with self.assertRaisesRegex(RuntimeError, 'assistance stopped'):
                    b.obj.load(gcmd)
                self.assertAlmostEqual(failed_at, b.e)
                self.assertEqual('parar', b.actuators[-1])
                self.assertFalse(gcmd.messages)

    def test_restart_during_nozzle_follow_ack_blocks_first_nozzle_feed(self):
        b = TestBench()
        motion = b.device.set_motion

        def restarted(channel, mode):
            motion(channel, mode)
            if mode == protocol.MOTION_ON_USE:
                b.device.status['session_id'] += 1

        b.device.set_motion = restarted
        with self.assertRaisesRegex(RuntimeError, 'restarted'):
            b.obj.load(Gcmd())
        self.assertAlmostEqual(20.0, b.e)
        self.assertEqual('parar', b.actuators[-1])

    def test_invalid_capture_completion_never_starts_nozzle_assistance(self):
        for failure, message in (('session', 'restarted'),
                                 ('sensor', 'entry sensor')):
            with self.subTest(failure=failure):
                b = TestBench()

                def interrupted(*args, **kwargs):
                    b.capture(*args, **kwargs)
                    if failure == 'session':
                        b.device.status['session_id'] += 1
                    else:
                        b.present = False

                b.obj.measurement._capturar_extrusora_primeiro = interrupted
                with self.assertRaisesRegex(RuntimeError, message):
                    b.obj.load(Gcmd())
                self.assertNotIn(protocol.MOTION_ON_USE, b.actuators)
                self.assertAlmostEqual(20.0, b.e)
                self.assertEqual('parar', b.actuators[-1])

    def test_unload_applies_override_only_after_sensor_clears(self):
        b = TestBench()
        b.motion(3, protocol.MOTION_BEFORE_PULL_BACK)
        b.obj.release(Gcmd(ENDPOINT='extruder'))
        self.assertAlmostEqual(b.reverse, 66)
        self.assertFalse(b.obj.sensor(b.endpoint))
        self.assertEqual(b.policies, [(3, 55.0)])
        self.assertEqual(b.device.status['motion'][3], 0)
        self.assertIn('bmcu0', b.obj.temporary_pullbacks)
        b.obj.adapt_operation(lambda g: None)(Gcmd())
        self.assertEqual(b.policies, [(3, 55.0), None])
        self.assertFalse(b.obj.temporary_pullbacks)

    def test_stuck_sensor_aborts_and_stops(self):
        b = TestBench()
        b.motion(3, protocol.MOTION_BEFORE_PULL_BACK)
        b.stuck = True
        with self.assertRaisesRegex(RuntimeError, 'did not clear'):
            b.obj.release(Gcmd())
        self.assertEqual(b.device.status['motion'][3], 0)
        self.assertFalse(b.policies)
        self.assertEqual(b.critical_depth, 0)

    def test_uart_reset_aborts_and_stops(self):
        b = TestBench()
        b.motion(3, protocol.MOTION_BEFORE_PULL_BACK)
        b.restart = True
        with self.assertRaisesRegex(RuntimeError, 'restarted'):
            b.obj.release(Gcmd())
        self.assertEqual(b.device.status['motion'][3], 0)

    def test_native_failure_restores_override(self):
        b = TestBench()
        b.obj.temporary_pullbacks['bmcu0'] = {}

        def fail(gcmd):
            raise RuntimeError('timeout')

        with self.assertRaisesRegex(RuntimeError, 'timeout'):
            b.obj.adapt_operation(fail)(Gcmd())
        self.assertEqual(b.policies, [None])
        self.assertFalse(b.obj.temporary_pullbacks)

    def test_load_restores_policy_without_stopping_follow(self):
        b = TestBench()
        b.obj.temporary_pullbacks['bmcu0'] = {}
        b.obj.adapt_operation(b.obj.load)(Gcmd())
        self.assertEqual(b.policies, [None])
        self.assertEqual(b.device.status['motion'][3], protocol.MOTION_ON_USE)

    def test_orca_adapter_and_existing_tools(self):
        b = TestBench()
        previous_calls = []
        for index in range(4):
            adapter = b.obj.adapt_tool(
                index, lambda g: previous_calls.append(g)
            )
            adapter(Gcmd(B=str(index + 1)))
            self.assertEqual(
                b.commands[-1], 'BMCU_CHANGE_TOOL_ENDER TOOL=%d' % (index + 1)
            )
            adapter(Gcmd())
        self.assertEqual(len(previous_calls), 4)
        with self.assertRaisesRegex(RuntimeError, 'do not match'):
            b.obj.adapt_tool(1, lambda g: None)(Gcmd(B='1'))

    def test_automatic_orca_tools_use_committed_map(self):
        for index in range(4):
            with self.subTest(index=index):
                b = TestBench()
                b.bmcu.print_map_active = True
                b.bmcu.print_tools = {
                    str(index + 1): {'device': 'bmcu0', 'channel': index}
                }
                previous_calls = []
                adapter = b.obj.adapt_tool(
                    index, lambda g: previous_calls.append(g)
                )
                adapter(Gcmd())
                self.assertEqual(
                    b.commands,
                    ['BMCU_CHANGE_TOOL_ENDER TOOL=%d' % (index + 1)],
                )
                self.assertFalse(previous_calls)

    def test_missing_map_tool_does_not_select_external_input(self):
        b = TestBench()
        b.bmcu.print_map_active = True
        b.bmcu.print_tools = {'4': {'device': 'bmcu0', 'channel': 3}}
        previous_calls = []
        with self.assertRaisesRegex(RuntimeError, 'print map'):
            b.obj.adapt_tool(0, lambda g: previous_calls.append(g))(Gcmd())
        self.assertFalse(b.commands)
        self.assertFalse(previous_calls)

    def test_inactive_map_preserves_native_tools(self):
        b = TestBench()
        b.bmcu.print_tools = {'1': {'device': 'bmcu0', 'channel': 0}}
        previous_calls = []
        b.obj.adapt_tool(0, lambda g: previous_calls.append(g))(Gcmd())
        self.assertEqual(len(previous_calls), 1)
        self.assertFalse(b.commands)

    def test_active_map_preserves_explicit_b_validation(self):
        b = TestBench()
        b.bmcu.print_map_active = True
        b.obj.adapt_tool(0, lambda g: self.fail('Tool nativo'))(Gcmd(B='1'))
        self.assertEqual(b.commands, ['BMCU_CHANGE_TOOL_ENDER TOOL=1'])
        with self.assertRaisesRegex(RuntimeError, 'do not match'):
            b.obj.adapt_tool(0, lambda g: None)(Gcmd(B='2'))
        self.assertEqual(len(b.commands), 1)

    def test_repeated_t0_uses_logical_tool_without_extra_purge(self):
        b = TestBench()
        b.bmcu.print_map_active = True
        b.bmcu.print_tools = {'1': {'device': 'bmcu0', 'channel': 3}}
        b.bmcu.get_status = lambda t: {'loaded_tool': 1}
        execute = b.gcode.run_script_from_command

        def dispatch(text):
            if text == 'BMCU_CHANGE_TOOL_ENDER TOOL=1':
                return b.obj.change_tool(Gcmd(TOOL='1'))
            return execute(text)

        b.gcode.run_script_from_command = dispatch
        adapter = b.obj.adapt_tool(0, lambda g: self.fail('Tool nativo'))
        adapter(Gcmd(B='1'))
        adapter(Gcmd())
        self.assertEqual(b.commands.count('BMCU_TOOL_CHANGE TOOL=1'), 2)
        self.assertNotIn('BMCU_TOOL_CHANGE TOOL=0', b.commands)
        self.assertFalse(b.actuators)
        self.assertEqual(b.e, 0)

    def test_tool_change_requires_homing(self):
        b = TestBench()
        b.toolhead.get_status = lambda t: {'homed_axes': ''}
        with self.assertRaisesRegex(RuntimeError, 'G28'):
            b.obj.change_tool(Gcmd(TOOL=2))
        self.assertFalse(b.commands)
        self.assertFalse(b.actuators)

    def test_encoder_check_precedes_next_channel(self):
        for distance, valid in [
            (55.58, True),
            (20.0, False),
            (-55.0, False),
        ]:
            b = TestBench()
            b.present = False
            start = b.device.status['meters'][3]
            b.obj.temporary_pullbacks['bmcu0'] = {
                'channel': 3,
                'start': start,
                'session': 3,
            }

            def wait(d, c, *args, **kwargs):
                self.assertEqual(kwargs['start_m'], start)
                d.status['meters'][c] = start - distance / 1000
                return {'encoder_mm': distance}

            b.obj.original_wait_pullback = wait
            if valid:
                return_value = b.obj.wait_pullback(
                    b.device, 3, 60.0, start_m=999
                )
                self.assertAlmostEqual(
                    return_value['after_switch_encoder_mm'], distance
                )
            else:
                with self.assertRaisesRegex(RuntimeError, 'next channel'):
                    b.obj.wait_pullback(b.device, 3, 60.0)
                self.assertEqual(b.actuators[-1], 'parar')

    def test_patches_are_idempotent_and_preserve_legacy_helper(self):
        original = (BASE / 'bmcu_medicao_original.txt').read_text()
        updated = installer.patch_sensor(original)
        self.assertEqual(installer.patch_sensor(updated), updated)
        self.assertEqual(
            original[original.index('class RetiradaAssistida:') :],
            updated[updated.index('class RetiradaAssistida:') :],
        )
        endpoint = (BASE / 'endpoints_original.txt').read_text()
        updated_endpoint = installer.patch_contract(endpoint)
        self.assertEqual(
            installer.patch_contract(updated_endpoint), updated_endpoint
        )
        self.assertEqual(
            updated_endpoint.count('priority = command not in'), 1
        )

    def test_include_preserves_save_config_and_repeated_install(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            config = home / 'printer_data/config'
            extras = home / 'klipper/klippy/extras'
            config.mkdir(parents=True)
            (extras / 'bmcu_core').mkdir(parents=True)
            saved = (
                '#*# <---------------------- SAVE_CONFIG ---'
                '------------------->\n#*# [bltouch]\n#*# z_'
                'offset = 1.887\n#*# [bed_mesh default]\n#*#'
                ' x_count = 9\n'
            )
            (config / 'printer.cfg').write_text(
                '[include mainsail.cfg]\n' + saved
            )
            (config / 'mainsail.cfg').write_text('')
            (extras / 'bmcu_measurement.py').write_text(
                (ROOT / 'integrations/bmcu/bmcu_measurement.py').read_text()
            )
            (extras / 'bmcu_core/endpoints.py').write_text(
                (BASE / 'endpoints_original.txt').read_text()
            )
            (extras / 'bmcu_core/manager.py').write_text(
                NATIVE_MANAGER
            )
            daemon = config / 'bmcu/runtime/scripts/bmcu_transportd.py'
            daemon.parent.mkdir(parents=True)
            daemon.write_text((BASE / 'transport_original.txt').read_text())
            impressao = config / 'impressao.cfg'
            inicio_antigo = (
                (BASE / 'impressao_bmcu_v2.cfg')
                .read_text()
                .replace('  BMCU_ENDER_MOVE_TO_PURGE\n', '')
                .replace(
                    '  M109 S{nozzle_temp}\n  G1 X5 Y20 F6000\n',
                    '  G1 X5 Y20 F6000\n  M109 S{nozzle_temp}\n',
                )
            )
            impressao.write_text(inicio_antigo)
            changes = installer.prepare(home)
            self.assertIn(b'BMCU_ENDER_MOVE_TO_PURGE', changes[impressao])
            root = changes[(config / 'printer.cfg').resolve()].decode()
            self.assertEqual(root[root.index('#*# <') :], saved)
            for p, data in changes.items():
                p.write_bytes(data)
            self.assertEqual(installer.prepare(home), changes)
            sequence = config / 'bmcu-multicor-ender.cfg'
            custom = re.sub(
                r'(?m)^purge_mm: .+$', 'purge_mm: 91', sequence.read_text()
            )
            for key, value in (('wipe_x', '-2.5'), ('wipes', '5'),
                               ('purge_x', '-5'), ('purge_y', '121')):
                custom = re.sub(r'(?m)^' + key + r': [^\n]*$',
                                key + ': ' + value, custom)
            sequence.write_text(custom)
            self.assertEqual(
                installer.prepare(home)[sequence], custom.encode()
            )
            overridden = installer.prepare(home, 43.75, 300)[sequence].decode()
            self.assertIn('purge_mm: 43.75', overridden)
            self.assertIn('retract_feedrate: 300', overridden)
            self.assertEqual(
                overridden, custom.replace('purge_mm: 91', 'purge_mm: 43.75')
            )
            for invalid in (float('nan'), float('inf'), -1, 0):
                with self.assertRaises(ValueError):
                    installer.prepare(home, invalid)
            settings = config / 'bmcu-controles-ajustes.cfg'
            custom_settings = settings.read_text().replace(
                'variable_tpu_nozzle: 230', 'variable_tpu_nozzle: 240'
            )
            settings.write_text(custom_settings)
            self.assertEqual(
                installer.prepare(home)[settings], custom_settings.encode()
            )
            self.assertEqual(root.count('[include bmcu-controles.cfg]'), 1)
            tip = config / 'bmcu-formacao-ponta.cfg'
            custom_tip = tip.read_text().replace(
                'variable_separation_f: 1200.0',
                'variable_separation_f: 1500.0',
            )
            tip.write_text(custom_tip)
            self.assertEqual(installer.prepare(home)[tip], custom_tip.encode())
            self.assertEqual(
                root.count('[include bmcu-formacao-ponta.cfg]'), 1
            )
            cutter = config / 'bmcu-cortador.cfg'
            custom_cutter = cutter.read_bytes().replace(
                b'variable_cut_feedrate: 300.0', b'variable_cut_feedrate: 240.0'
            )
            cutter.write_bytes(custom_cutter)
            self.assertEqual(installer.prepare(home)[cutter], custom_cutter)
            self.assertEqual(root.count('[include bmcu-cortador.cfg]'), 1)
            with_servo = installer.prepare(
                home, pino_servo_cortador='host:gpiochip1/gpio73'
            )
            servo = config / 'bmcu-cortador-servo.cfg'
            self.assertIn(b'pin: host:gpiochip1/gpio73', with_servo[servo])
            self.assertNotIn(b'initial_angle', with_servo[servo])
            for path, data in with_servo.items():
                path.write_bytes(data)
            self.assertEqual(
                with_servo,
                installer.prepare(
                    home, pino_servo_cortador='host:gpiochip1/gpio73'
                ),
            )
            adjusted_servo = servo.read_bytes().replace(b'0.001', b'0.0011')
            servo.write_bytes(adjusted_servo)
            self.assertEqual(
                adjusted_servo,
                installer.prepare(
                    home, pino_servo_cortador='host:gpiochip1/gpio73'
                )[servo],
            )
            for invalid in (
                'host:gpio73',
                'mcu:PA0',
                'host:gpiochip1/gpio73\n[other]',
                'host:gpiochip1/gpio74',
            ):
                with self.assertRaises(ValueError):
                    installer.prepare(home, pino_servo_cortador=invalid)

    def test_cutter_pin_rejects_sensor_conflicts_and_missing_host_mcu(self):
        model = 'Generic host'
        with self.assertRaises(ValueError):
            installer.validar_pino_cortador('host:gpiochip1/gpio73', {}, model)
        config = {
            'mcu host': {},
            'filament_switch_sensor bmcu_entry': {
                'switch_pin': '^!host:gpiochip1/gpio73'
            },
        }
        with self.assertRaisesRegex(ValueError, 'reserved'):
            installer.validar_pino_cortador(
                'host:gpiochip1/gpio73', config, model
            )
        installer.validar_pino_cortador('host:gpiochip1/gpio74', config, model)

    def test_cortador_rejeita_pc9_do_pmic_na_zero3(self):
        for modelo in ('OrangePi Zero3\x00', 'Orange Pi Zero 3'):
            with self.subTest(modelo=modelo):
                with self.assertRaisesRegex(ValueError, 'PMIC'):
                    installer.validar_pino_cortador(
                        'host:gpiochip1/gpio73', {'mcu host': {}}, modelo
                    )
                installer.validar_pino_cortador(
                    'host:gpiochip1/gpio72', {'mcu host': {}}, modelo
                )
        installer.validar_pino_cortador(
            'host:gpiochip1/gpio73', {'mcu host': {}}, 'Outra placa'
        )

    def test_native_capture_starts_extruder_before_feeder(self):
        original = (BASE / 'manager_original.txt').read_text()
        updated = installer.patch_pre_capture(original)
        self.assertEqual(installer.patch_pre_capture(updated), updated)
        root = ast.parse(updated)
        conditional = next(
            n
            for n in ast.walk(root)
            if isinstance(n, ast.If)
            and 'BMCU_PREPARE_ENDER' in ast.dump(n.test)
        )
        for macro, expected in [
            ('BMCU_PREPARE_ENDER', 'parar'),
            ('OUTRO_CALLBACK', 'avancar'),
        ]:
            actions = []
            device = types.SimpleNamespace(
                name='bmcu0',
                stop_all=lambda: actions.append('parar'),
                set_motion=lambda c, m: actions.append('avancar'),
            )
            destination = types.SimpleNamespace(get=lambda *args: macro)
            ctx = dict(
                generic_contract=True,
                endpoint=destination,
                device=device,
                channel=3,
                protocol=protocol,
            )
            exec(
                compile(
                    ast.Module(body=[conditional], type_ignores=[]),
                    '<pre_captura>',
                    'exec',
                ),
                ctx,
            )
            self.assertEqual(actions, [expected])
            if expected == 'parar':
                self.assertEqual(destination._ender_load_context, ('bmcu0', 3))

    def test_transport_priority_is_limited_to_contract_callbacks(self):
        source = installer.patch_contract(
            (BASE / 'endpoints_original.txt').read_text()
        )
        tree = ast.parse(source)
        node = next(
            n
            for c in tree.body
            if isinstance(c, ast.ClassDef)
            for n in c.body
            if isinstance(n, ast.FunctionDef)
            and n.name == '_run_generic_contract_macro'
        )
        namespace = {}
        exec(
            compile(
                ast.Module(body=[node], type_ignores=[]), '<contrato>', 'exec'
            ),
            namespace,
        )
        priorities = []
        for command, expected in [
            ('BMCU_PREPARE_ENDER', False),
            ('BMCU_RELEASE_ENDER', False),
            ('OUTRO_CALLBACK', True),
        ]:
            destination = types.SimpleNamespace(
                name='extruder',
                _required_generic_macro=lambda k, l: command,
                _gcode_param=lambda v: v,
                _run=lambda script, printer_priority: priorities.append(
                    printer_priority
                ),
            )
            namespace['_run_generic_contract_macro'](destination, 'k', 'l')
            self.assertEqual(priorities[-1], expected)

    def test_configuration_templates_use_klipper_syntax(self):
        from jinja2 import Environment

        parser = configparser.RawConfigParser()
        parser.read_string(installer.CONFIGURATION)
        config = ROOT / 'config/ender3-v3-se-validada'
        parser.read(
            [config / 'impressao.cfg', config / 'bmcu-escova-bico.cfg'],
            encoding='utf-8',
        )
        env = Environment(
            block_start_string='{%',
            block_end_string='%}',
            variable_start_string='{',
            variable_end_string='}',
        )

        def fail(text):
            raise RuntimeError(text)

        context = dict(
            params={'BED_TEMP': '80', 'NOZZLE_TEMP': '230', 'TOOL': '2'},
            printer={
                'bmcu': {
                    'active_operations': {},
                    'print_map_active': False,
                    'print_plan_open': False,
                    'loaded_tools': {'bmcu0:1': {}},
                    'devices': [
                        dict(loaded_channels=[], uncertain_channels=[])
                    ],
                },
                'gcode': {'commands': {'_ENDER_FRONT_BRUSH': {}}},
                'print_stats': {'state': 'standby'},
                'toolhead': {
                    'homed_axes': 'xyz',
                    'axis_maximum': {'z': 250},
                    'position': {'z': 5},
                },
                'filament_switch_sensor bmcu_entry': {
                    'filament_detected': False
                },
            },
            rawparams='ENDPOINT=extruder MATERIAL=PETG REASON=load',
            action_raise_error=fail,
            action_respond_info=lambda _: '',
        )
        for section in parser.sections():
            if not section.startswith('gcode_macro '):
                continue
            result = env.from_string(parser[section]['gcode']).render(
                **context
            )
            if section == 'gcode_macro ENDER_START_MULTICOLOR':
                self.assertIn('M140 S80.0', result)
                self.assertIn('M109 S230.0', result)
                self.assertNotIn('G1 E', result)
            if section in (
                'gcode_macro ENDER_START_PRINT',
                'gcode_macro ENDER_START_MULTICOLOR',
            ):
                self.assertEqual(
                    result.strip().splitlines()[0].strip(),
                    '_ENDER_FRONT_BRUSH MODE=ARM',
                )
                self.assertEqual(
                    result.strip().splitlines()[-1].strip(),
                    '_ENDER_FRONT_BRUSH MODE=START',
                )
            if section == 'gcode_macro ENDER_END_PRINT':
                self.assertIn('TURN_OFF_HEATERS', result)
                self.assertNotIn('_ENDER_FRONT_BRUSH', result)
            if section == 'gcode_macro BMCU_SETUP_MULTICOLOR':
                self.assertIn('CONTACT_TIMEOUT=180', result)
                self.assertNotIn('UNLOAD_RETRACT_MM', result)
        context['printer']['filament_switch_sensor bmcu_entry'][
            'filament_detected'
        ] = True
        with self.assertRaisesRegex(RuntimeError, 'entry sensor'):
            env.from_string(
                parser['gcode_macro BMCU_SETUP_MULTICOLOR']['gcode']
            ).render(**context)


if __name__ == '__main__':
    unittest.main(verbosity=2)
