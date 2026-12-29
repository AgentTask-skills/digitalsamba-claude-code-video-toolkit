"""A lifelike generated model: told lids and lips, touching cuffs, and one bad hand."""

from pathlib import Path
import os
import shutil
import subprocess
import unittest

import numpy as np

from lib.blender.facepaint import eye_from_lids, lips_from_line, measure_eye

ROOT = Path(__file__).resolve().parents[2]
BLENDER = os.environ.get("BLENDER") or shutil.which("blender")


class ToldFaceTests(unittest.TestCase):
    def patch(self):
        P = np.ones((110, 220, 4), dtype=np.float32)
        P[..., :3] = (0.7, 0.5, 0.4)                     # skin alone: there is no painted eye to find
        return P

    def test_told_lids_give_the_opening(self):
        P = self.patch()
        self.assertIsNone(measure_eye(P))
        x = np.linspace(0.008, 0.036, 9)
        bow = 0.005 * np.sin(np.linspace(0, np.pi, 9))
        upper, lower = list(zip(x, 0.011 + bow)), list(zip(x, 0.011 - bow))
        e = eye_from_lids(P, upper, lower, (0.022, 0.0112, 0.006))
        self.assertAlmostEqual(e["open"][0], 0.028, delta=0.0006)
        self.assertAlmostEqual(e["open"][1], 0.010, delta=0.0008)
        self.assertGreater(e["plates"]["data"][55, 110, 0], 0.9)
        self.assertLess(e["plates"]["data"][100, 110, 0], 0.1)
        turned = eye_from_lids(P, upper[::-1], lower[::-1], (0.022, 0.0112, 0.006))
        self.assertEqual(turned["open"], e["open"])      # either end of a line may come first

    def test_lids_too_small_to_draw_are_refused(self):
        line = [(0.010, 0.011), (0.0102, 0.011)]
        self.assertIsNone(eye_from_lids(self.patch(), line, line, (0.010, 0.011, 0.006)))

    def test_told_line_sets_the_mouth(self):
        got = lips_from_line([(x, 0.001 + 2 * x * x) for x in np.linspace(0.026, -0.020, 11)])
        self.assertAlmostEqual(got["width"], 0.046)
        self.assertAlmostEqual(got["centre"], 0.003)
        np.testing.assert_allclose(got["line"], [2, 0, 0.001], atol=1e-9)


@unittest.skipUnless(BLENDER, "Blender required")
class FitTests(unittest.TestCase):
    def probe(self, scene):
        run = subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1", "--python-expr", scene],
                             cwd=ROOT, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:] + run.stderr[-3000:])

    def test_touching_cuffs_part_cleanly(self):
        self.probe("""
import sys
import bpy, bmesh
sys.path.insert(0, "lib/blender")
from fit_model import own_leg, part_legs

# two tubes side by side, joined over a patch near the foot
bm = bmesh.new()
rings = {}
for s in (-1, 1):
    bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=.05, radius2=.05, depth=.4,
                          matrix=__import__("mathutils").Matrix.Translation((s * .06, 0, .2)))
bmesh.ops.subdivide_edges(bm, edges=[e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) > .1], cuts=7)
bm.verts.ensure_lookup_table()
near = {s: sorted((v for v in bm.verts if v.co.x * s > 0 and abs(v.co.y) < .03 and abs(v.co.x) < .02 and .04 < v.co.z < .2),
                  key=lambda v: (round(v.co.z, 3), v.co.y)) for s in (-1, 1)}
gone = [f for f in bm.faces if all(v in near[-1] for v in f.verts) or all(v in near[1] for v in f.verts)]
assert gone
bmesh.ops.delete(bm, geom=gone, context="FACES_ONLY")
loops = [e for e in bm.edges if e.is_boundary]
bmesh.ops.bridge_loops(bm, edges=loops)
me = bpy.data.meshes.new("legs"); bm.to_mesh(me); bm.free()
ob = bpy.data.objects.new("legs", me); bpy.context.collection.objects.link(ob)
g = {n: ob.vertex_groups.new(name=n) for n in ("shin.L", "shin.R")}
for v in me.vertices:
    left = .5 + .5 * max(-1, min(1, v.co.x / .03))
    for n, w in (("shin.L", left), ("shin.R", 1 - left)):
        if w > 0: g[n].add([v.index], w, "REPLACE")
assert own_leg(ob, .5) > 0
for v in me.vertices:
    assert len(v.groups) == 1 and abs(v.groups[0].weight - 1) < 1e-5, [(q.group, q.weight) for q in v.groups]
assert own_leg(ob, .5) == 0
assert part_legs(ob) > 0
bm = bmesh.new(); bm.from_mesh(me)
assert not [e for e in bm.edges if e.is_boundary], "a cuff was left open"
assert all(len({v.co.x > 0 for v in f.verts}) == 1 for f in bm.faces)
""")

    def test_one_bad_hand_is_skipped_and_two_are_refused(self):
        self.probe("""
import sys
import types
import bpy
sys.path.insert(0, "lib/blender")
import hands

class Stop(Exception):
    pass

bad = set()
seen = []
hands._colours = lambda ob: (None, None)
hands.find_hand = lambda ob, side, *a: {"centre": None, "normal": None, "side": side}
def cut(donor, theirs, name, faces):
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name)); ob["side"] = theirs["side"]; return ob
hands.cut_hand = cut
def fingers(piece, *a):
    side = piece["side"]
    if side in bad:
        raise SystemExit(f"hands: found 2 finger(s) on hand {side}")
    seen.append(side)
    raise Stop
hands.find_fingers = fingers
body = donor = bpy.data.objects["Cube"]
bad = {1}
try:
    hands.graft(body, donor, {})
except Stop:
    pass
assert seen == [-1], seen                     # the bad left hand did not end the fit
bad = {1, -1}
try:
    hands.graft(body, donor, {})
except SystemExit as error:
    assert "found 2 finger" in str(error)
else:
    raise AssertionError("two bad hands were accepted")
""")


if __name__ == "__main__":
    unittest.main()
