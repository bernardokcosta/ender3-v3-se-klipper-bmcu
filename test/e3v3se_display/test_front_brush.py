import os
import sys
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "klippy"))

from extras import e3v3se_front_brush as front_brush
from gcode import CommandError


class Command:
    error = CommandError

    def __init__(self, **params):
        self.params = params
        self.messages = []

    def get(self, name, default=None):
        return self.params.get(name, default)

    def get_int(self, name, default=None):
        return int(self.params.get(name, default))

    def respond_info(self, message):
        self.messages.append(message)


class Bench:
    def __init__(self, sections=()):
        self.sections = set(sections)
        self.handlers = {}
        self.scripts = []
        self.moves = []
        self.position = [100., 110., 1., 0.]
        self.hot = True
        self.busy = False
        self.state = "standby"
        self.fail_move = False
        self.settings = dict(clean_on_start=1, start_x=30., start_y=2.,
                             end_x=45., end_y=2., wipe_z=1.5, travel_z=12.,
                             wipes=2)
        self.sd = types.SimpleNamespace(
            current_file=None, must_pause_work=False,
            is_active=lambda: self.state == "printing",
            is_cmd_from_sd=lambda: self.state == "printing",
            get_file_position=lambda: 120)
        self.start_macro = types.SimpleNamespace(in_script=False)
        self.objects = {
            "gcode": types.SimpleNamespace(
                error=CommandError, register_command=self.register,
                run_script_from_command=self.scripts.append),
            "toolhead": types.SimpleNamespace(
                manual_move=self.move, wait_moves=lambda: None,
                get_position=lambda: list(self.position),
                get_status=lambda time: {
                    "homed_axes": "xyz", "axis_minimum": [-6, -14, -3],
                    "axis_maximum": [230, 230, 250]}),
            "extruder": types.SimpleNamespace(
                get_status=lambda time: {"can_extrude": self.hot}),
            "print_stats": types.SimpleNamespace(
                get_status=lambda time: {
                    "state": self.state, "has_extruded": False,
                    "info": {"current_layer": 0}}),
            "virtual_sdcard": self.sd,
            "pause_resume": types.SimpleNamespace(is_paused=False),
            "e3v3se_display": types.SimpleNamespace(
                is_operation_busy=lambda: self.busy),
            front_brush.SETTINGS: types.SimpleNamespace(
                get_status=lambda time: self.settings),
            "gcode_macro ENDER_START_PRINT": self.start_macro,
        }
        reactor = types.SimpleNamespace(monotonic=lambda: 0.)
        self.printer = types.SimpleNamespace(
            lookup_object=lambda name, default=None:
                self.objects.get(name, default),
            get_reactor=lambda: reactor)
        config = types.SimpleNamespace(
            get_printer=lambda: self.printer,
            has_section=lambda name: name in self.sections)
        self.brush = front_brush.load_config(config)

    def register(self, name, handler, desc=None):
        self.handlers[name] = handler

    def move(self, coordinates, speed):
        if self.fail_move:
            raise RuntimeError("Move failed")
        self.moves.append(tuple(coordinates))
        for axis, value in enumerate(coordinates):
            if value is not None:
                self.position[axis] = value

    def run(self, **params):
        return self.handlers["_ENDER_FRONT_BRUSH"](Command(**params))


class KlipperOnlyFrontBrushTest(unittest.TestCase):
    def test_command_is_owned_by_the_bmcu_integration_when_present(self):
        self.assertIn("_ENDER_FRONT_BRUSH", Bench().handlers)
        bench = Bench(sections=("bmcu_ender_integration",))
        self.assertNotIn("_ENDER_FRONT_BRUSH", bench.handlers)
        self.assertFalse(bench.brush.get_status(0.)["active"])

    def test_manual_wipe_works_without_bmcu(self):
        bench = Bench()
        with self.assertRaisesRegex(CommandError, "CONFIRM=1"):
            bench.run(MODE="MANUAL")
        bench.run(MODE="MANUAL", CONFIRM=1)
        wipe_moves = [move for move in bench.moves if move == (45., 2.)]
        self.assertEqual(2, len(wipe_moves))
        self.assertIn((None, None, 1.5), bench.moves)
        self.assertEqual([100., 110.], bench.position[:2])

    def test_busy_screen_or_cold_nozzle_blocks_before_motion(self):
        bench = Bench()
        bench.busy = True
        with self.assertRaisesRegex(CommandError, "filament operation"):
            bench.run(MODE="MANUAL", CONFIRM=1)
        bench.busy = False
        bench.hot = False
        with self.assertRaisesRegex(CommandError, "Heat the nozzle"):
            bench.run(MODE="MANUAL", CONFIRM=1)
        bench.run(MODE="TEST", CONFIRM=1)
        self.assertNotIn((None, None, 1.5), bench.moves)

    def test_print_start_wipes_once_after_the_prime_line(self):
        bench = Bench()
        bench.state = "printing"
        bench.sd.current_file = object()
        bench.start_macro.in_script = True
        bench.run(MODE="ARM")
        self.assertEqual([], bench.moves)
        bench.run(MODE="START")
        self.assertTrue(bench.moves)
        self.assertEqual([100., 110., 1.], bench.position[:3])
        count = len(bench.moves)
        bench.run(MODE="START")
        self.assertEqual(count, len(bench.moves))

    def test_motion_error_is_a_command_error_and_stops_heaters_only(self):
        bench = Bench()
        bench.fail_move = True
        with self.assertRaisesRegex(CommandError, "Move failed"):
            bench.run(MODE="MANUAL", CONFIRM=1)
        self.assertEqual([], bench.scripts)
        bench.state = "printing"
        bench.sd.current_file = object()
        bench.start_macro.in_script = True
        bench.run(MODE="ARM")
        with self.assertRaisesRegex(CommandError, "Move failed"):
            bench.run(MODE="START")
        self.assertEqual(["TURN_OFF_HEATERS"], bench.scripts)


if __name__ == "__main__":
    unittest.main()
