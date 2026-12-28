"""A small thing stays where it stands as a hand takes it and leaves it (headless Blender, the clay cast and a fingered body)."""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import blender_render  # noqa: E402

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


# A low table, near the end of a fingered arm: the search settles a little way out there, and a check that ran only on an
# exact landing left a finger 42 mm in the table.
LOW = """
import sys
import bpy
sys.path.insert(0, "lib/blender")
import acting
import cast
import kit
from character import ClayPerson
from mathutils import Vector

for verb, reach, drop in (("pick_up", 0.55, 0.86), ("leave_small", 0.45, 0.90)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    kit.setup_render(24, (64, 64), engine="eevee", samples=1, exposure=0.0)
    p = ClayPerson("lead", cast.resolve({"id": "mara", "model": "mara-fitted.blend"}, sys.argv[-1]))
    p.place("stand", (0, 0))
    bpy.context.view_layer.update()
    arm = 0.7122 * p.arm + p.hand_len
    spot = p.spine.matrix_world @ Vector(p.SH[-1]) + Vector((-0.03, -reach * arm, -drop * arm))
    held, stood = kit.empty("held"), kit.empty("stood")
    stood.location = spot
    if verb == "pick_up":
        held.scale = (0, 0, 0)
        acting.pick_up(p, held, stood, 20, 44)
    else:
        acting.hold_small(p, held, 1)
        acting.leave_small(p, held, stood, spot, 20, 44)
    bpy.context.scene.frame_set(45 if verb == "pick_up" else 44)
    bpy.context.view_layer.update()
    jump = 1000 * (held.matrix_world.translation - spot).length
    print("LOW", verb, round(jump, 1), round(1000 * (spot.z - acting._hand_skin(p, "R")[:, 2].min()), 1), flush=True)
"""


@unittest.skipUnless(shutil.which("blender"), "Blender required")
class SmallThingTest(unittest.TestCase):
    def test_it_does_not_jump_as_it_changes_hands(self):
        done = subprocess.run(["blender", "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", SCRIPT],
                              cwd=ROOT, capture_output=True, text=True, timeout=240)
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

    def test_fingers_stop_at_a_low_table(self):
        mara = ROOT / "tests" / "fixtures" / "blender-fitted"
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()) as said:
                code = blender_render.fit(mock.Mock(model=str(mara / "mara.glb"), fit=str(mara / "fit.json"),
                                                    out=str(Path(tmp) / "mara-fitted.blend"), preview=None))
            self.assertEqual(code, 0, said.getvalue()[-2000:])
            done = subprocess.run(["blender", "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", LOW,
                                   "--", tmp], cwd=ROOT, capture_output=True, text=True, timeout=240)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
        rows = [line.split() for line in done.stdout.splitlines() if line.startswith("LOW")]
        self.assertEqual(len(rows), 2, done.stdout[-2000:])
        for _, verb, jump, sunk in rows:
            with self.subTest(verb=verb):
                self.assertLess(float(sunk), 5.0, "a finger is in the table (mm)")
                self.assertLess(float(jump), 60.0, "it jumps (mm)")


if __name__ == "__main__":
    unittest.main()
