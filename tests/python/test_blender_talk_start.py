"""Speech on a shot that does not begin on frame 1: the mouth opens on the word, whatever frame the film starts on."""

from pathlib import Path
import os
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
BLENDER = os.environ.get("BLENDER") or shutil.which("blender")

SCENE = """
import sys
import types
import bpy
sys.path.insert(0, "lib/blender")
import acting

FPS = 24
WORDS = [("ah", 1.0, 1.4), ("ah", 2.0, 2.4)]

def spoken(first):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    me = bpy.data.meshes.new("face")
    me.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    face = bpy.data.objects.new("face", me)
    neck = bpy.data.objects.new("neck", None)
    for ob in (face, neck):
        bpy.context.scene.collection.objects.link(ob)
    face.shape_key_add(name="Basis")
    keys = tuple(face.shape_key_add(name=n) for n in ("talk", "talk_round", "talk_jaw"))
    p = types.SimpleNamespace(mouth=face, neck=neck, talk_blocks=keys)
    acting.talk(p, WORDS, lambda t: round(first + t * FPS), FPS)
    out = []
    for i in range(round(3 * FPS)):
        bpy.context.scene.frame_set(first + i)
        out.append(round(keys[0].value, 4))
    return out

one, late = spoken(1), spoken(61)
assert one == late, (one, late)
assert max(one[:22]) == 0, one                # shut until the first word
assert one[round(1.2 * FPS)] > 0.5, one       # open in the middle of it
assert one[round(1.7 * FPS)] == 0, one        # shut in the gap
"""


@unittest.skipUnless(BLENDER, "Blender required")
class TalkStartTests(unittest.TestCase):
    def test_the_mouth_opens_on_the_word_from_any_first_frame(self):
        run = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", SCENE],
                             cwd=ROOT, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
