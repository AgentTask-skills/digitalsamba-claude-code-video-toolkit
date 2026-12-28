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

for radius, frames in ((0.0, 24), (0.028, 24), (0.028, 10), (0.028, 3)):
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
            acting.pick_up(p, held, stood, 12, 12 + frames)
            at = 13 + frames
        else:
            acting.hold_small(p, held, 1)
            acting.leave_small(p, held, stood, spot, 12, 12 + frames)
            at = 12 + frames
        bpy.context.scene.frame_set(at)
        bpy.context.view_layer.update()
        jump = 1000 * (held.matrix_world.translation - spot).length
        skin = acting._hand_skin(p, "R")
        sunk = 1000 * (spot.z - radius - skin[:, 2].min())
        way = []
        for f in range(6, 14 + frames):
            bpy.context.scene.frame_set(f)
            way.append(p.hand_t[-1].matrix_world.translation.copy())
        step = [100 * (b - a).length for a, b in zip(way, way[1:])]
        print("JUMP", verb, radius, frames, round(jump, 1), round(sunk, 1), round(max(step), 1), round(max(step[:6]), 1), flush=True)
"""


@unittest.skipUnless(shutil.which("blender"), "Blender required")
class SmallThingTest(unittest.TestCase):
    def test_it_does_not_jump_as_it_changes_hands(self):
        done = subprocess.run(["blender", "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", SCRIPT],
                              cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=240)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        jumps = [line.split() for line in done.stdout.splitlines() if line.startswith("JUMP")]
        self.assertEqual(len(jumps), 8, done.stdout[-2000:])
        for _, verb, *numbers in jumps:
            radius, frames, jump, sunk, step, early = map(float, numbers)
            with self.subTest(verb=verb, radius=radius, frames=frames):
                # (the hand stops at the table top, so what it holds comes up to meet it: a thin thing, and a ball in
                # the clay cast's mitten, which has no fingers to curl. It was 184 to 198 mm)
                close = radius and verb == "pick_up"
                self.assertLess(jump, 5.0 if close else 60.0, "it jumps (mm)")
                self.assertLess(sunk, 5.0, "a finger is in the table (mm)")
                self.assertLess(early, 1.0, "the hand sets off before its beat (cm a frame)")
                if frames >= 10:
                    self.assertLess(step, 13.0, "the hand snaps (cm a frame)")


if __name__ == "__main__":
    unittest.main()
