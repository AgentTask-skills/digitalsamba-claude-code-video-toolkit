"""A small thing stays where it stands as a hand takes it and leaves it (headless Blender, the clay cast)."""

import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = """
import sys
import bpy
sys.path.insert(0, "lib/blender")
import acting
import cast
import kit
from character import ClayPerson
from mathutils import Vector

for radius in (0.0, 0.028):
    for verb in ("pick_up", "leave_small"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        kit.setup_render(24, (64, 64), engine="eevee", samples=1, exposure=0.0)
        p = ClayPerson("lead", cast.resolve({"id": "lead", "seed": 8}, "."))
        p.place("stand", (0, 0))
        bpy.context.view_layer.update()
        shoulder = p.spine.matrix_world @ Vector(p.SH[-1])
        spot = shoulder + Vector((0.05, -0.45, -0.42))
        held, stood = kit.empty("held"), kit.empty("stood")
        for ob in (held, stood):
            if radius:
                ob["radius"] = radius
        stood.location = spot
        if verb == "pick_up":
            held.scale = (0, 0, 0)
            acting.pick_up(p, held, stood, 12, 36)
            at = 37
        else:
            acting.hold_small(p, held, 1)
            acting.leave_small(p, held, stood, spot, 12, 36)
            at = 36
        bpy.context.scene.frame_set(at)
        bpy.context.view_layer.update()
        print("JUMP", verb, radius, round(1000 * (held.matrix_world.translation - spot).length, 1), flush=True)
"""


@unittest.skipUnless(shutil.which("blender"), "Blender required")
class SmallThingTest(unittest.TestCase):
    def test_it_does_not_jump_as_it_changes_hands(self):
        done = subprocess.run(["blender", "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", SCRIPT],
                              cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=240)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        jumps = [line.split() for line in done.stdout.splitlines() if line.startswith("JUMP")]
        self.assertEqual(len(jumps), 4, done.stdout[-2000:])
        for _, verb, radius, mm in jumps:
            self.assertLess(float(mm), 5.0, f"{verb}, radius {radius} m: it jumps {mm} mm")


if __name__ == "__main__":
    unittest.main()
