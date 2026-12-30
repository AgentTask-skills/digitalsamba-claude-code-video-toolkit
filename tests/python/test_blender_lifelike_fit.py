"""A lifelike generated model: told lids and lips, touching cuffs, and one bad hand."""

from pathlib import Path
import os
import shutil
import subprocess
import unittest
from unittest import mock

import numpy as np

from lib.blender import facepaint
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


class MeasureToldFaceTests(unittest.TestCase):
    """measure() from the fit's face to the eyes and lips, with a model that shows bare skin."""

    def face(self, shift=0.0, inward=0.0):
        def lid(x, way):
            xs = np.linspace(x - 0.014, x + 0.014, 9)
            bow = 0.005 * np.sin(np.linspace(0, np.pi, 9))
            return {"upper": [[a, 1.5 + b] for a, b in zip(xs, bow)], "lower": [[a, 1.5 - b] for a, b in zip(xs, bow)],
                    "iris": [x + way * inward, 1.5, 0.006]}
        return {"eyes": [[shift - 0.03, 1.5], [shift + 0.03, 1.5]], "eye_size": [0.028, 0.010], "mouth": [shift, 1.43],
                "mouth_width": 0.05, "paint": "keep", "lids": [lid(shift - 0.03, 1), lid(shift + 0.03, -1)],
                "lip_line": [[shift + x, 1.43 + 2 * x * x] for x in np.linspace(-0.023, 0.023, 7)]}

    def measure(self, face, centre_x=0.0):
        def skin(ob, x0, x1, z0, z1, step):
            P = np.ones((round((z1 - z0) / step), round((x1 - x0) / step), 4), dtype=np.float32)
            P[..., :3] = (0.7, 0.5, 0.4)
            return P, None
        with mock.patch.object(facepaint, "sample_front", skin):
            return facepaint.measure(None, face, centre_x)

    def test_the_middle_of_the_model_is_taken_off_once(self):
        for shift in (0.0, 0.04):
            seen = self.measure(self.face(shift), shift)
            for e, x in zip(seen["eyes"], (-0.03, 0.03)):
                self.assertAlmostEqual(e["box"][0] + e["iris"][0], x, places=6)
                self.assertAlmostEqual(e["open"][0], 0.028, delta=0.0006)
            self.assertAlmostEqual(seen["lips"]["centre"], 0, places=6)

    def test_a_lip_line_counts_where_the_paint_shows_no_lips(self):
        lips = self.measure(self.face())["lips"]
        self.assertAlmostEqual(lips["width"], 0.046)
        self.assertTrue({"upper", "lower", "colour", "corners_up", "centre", "line"} <= set(lips))
        with mock.patch.object(facepaint, "measure_lips", side_effect=AssertionError("read under a moustache")):
            self.assertAlmostEqual(self.measure({**self.face(), "moustache": True})["lips"]["width"], 0.046)

    def test_centring_the_gaze_keeps_the_told_lids(self):
        face = self.face(inward=0.003)
        plain, centred = self.measure(face), self.measure({**face, "centre_gaze": True})
        self.assertEqual(centred["eyes"][0]["open"], plain["eyes"][0]["open"])
        self.assertLess(centred["rest_offsets"][0], 0)
        self.assertGreater(centred["rest_offsets"][1], 0)

    def test_wrong_lines_say_what_is_wrong(self):
        face = self.face()
        lids = face["lids"]
        turned = [{**e, "upper": e["lower"], "lower": e["upper"]} for e in lids]
        for change, words in (({"lids": lids[:1]}, "both eyes"), ({"lids": lids[::-1]}, "may be swapped"),
                              ({"lids": turned}, "they are swapped"), ({"lip_line": [[0, 1.4]]}, "three or more"),
                              ({"lip_line": [[0, 1.4], [0.01], [0.02, 1.4]]}, "three or more"), ({"lids": [None, lids[1]]}, "need iris"),
                              ({"lids": [{k: v for k, v in e.items() if k != "iris"} for e in lids]}, "need iris")):
            with self.assertRaisesRegex(ValueError, words):
                self.measure({**face, **change})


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

    BLOCKS = """
import sys
import bpy, bmesh
sys.path.insert(0, "lib/blender")
from fit_model import part_legs

def model(cells, size, side_of):
    # the outer faces of a set of cubes, weighted whole to one leg or to the hips
    bm, V = bmesh.new(), {}
    uv = bm.loops.layers.uv.new("UV")
    def at(p):
        if p not in V: V[p] = bm.verts.new([c * size for c in p])
        return V[p]
    for c in cells:
        for ax in range(3):
            for end in (0, 1):
                n = list(c); n[ax] += 1 if end else -1
                if tuple(n) in cells: continue
                a, b = [i for i in range(3) if i != ax]
                quad = []
                for u, w in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    q = list(c); q[ax] += end; q[a] += u; q[b] += w
                    quad.append(at(tuple(q)))
                f = bm.faces.new(quad)
                for loop in f.loops: loop[uv].uv = (0.7, 0.7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new("m"); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new("m", me); bpy.context.collection.objects.link(ob)
    g = {n: ob.vertex_groups.new(name=n) for n in ("hips", "shin.L", "shin.R")}
    for v in me.vertices: g[side_of(v.co)].add([v.index], 1, "REPLACE")
    return ob

def leg(co):
    return "hips" if co.z > .81 else "shin.L" if co.x > .001 else "shin.R"

def across(ob):
    return sum(1 for p in ob.data.polygons if len({leg(ob.data.vertices[i].co) for i in p.vertices} - {"hips"}) > 1)

def open_edges(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data); n = sum(e.is_boundary for e in bm.edges); bm.free(); return n
"""

    def test_legs_joined_at_the_thigh_are_not_joined_again(self):
        self.probe(self.BLOCKS + """
for join in (.7, .5, .2):
    cells = {(i, j, k) for k in range(25) for i in range(-4, 4) for j in range(-2, 2)
             if k >= 20 or i not in (-1, 0) or k * .04 >= join}
    ob = model(cells, .04, leg)
    assert across(ob) > 0
    assert part_legs(ob) > 0
    assert across(ob) == 0, (join, across(ob))
    assert "leg" not in ob.data.attributes
""")

    def test_a_sliver_goes_and_a_shoe_and_a_skirt_stay(self):
        self.probe(self.BLOCKS + """
# two long legs that never meet, with a sliver between them, and shoes welded to each other
legs = {(i, j, k) for k in range(10, 90) for i in (-8, -7, 6, 7) for j in (0, 1)}
shoes = {(i, j, k) for k in range(0, 4) for i in range(-6, 6) for j in range(-10, 4)}
sliver = {(i, 0, 6) for i in (-1, 0)}
def side(co): return "shin.L" if co.x > 0 else "shin.R"
def count(ob, test): return sum(1 for v in ob.data.vertices if test(v.co))
is_sliver = lambda co: .055 < co.z < .075
is_shoe = lambda co: co.z < .045
ob = model(legs | shoes | sliver, .01, side)
was = count(ob, is_shoe)
assert count(ob, is_sliver) and part_legs(ob) > 0
assert count(ob, is_sliver) == 0
assert count(ob, is_shoe) == was, (was, count(ob, is_shoe))
assert open_edges(ob) == 0
uv = ob.data.uv_layers.active.data
assert all(abs(d.uv[0] - .7) < 1e-4 for d in uv), "a new face has no paint"
skirt = model(legs | shoes | sliver, .01, side)
part_legs(skirt, .5)
assert open_edges(skirt) > 0 and count(skirt, is_sliver) > 0
""")

    def test_an_open_trouser_hem_stays_open(self):
        self.probe(self.BLOCKS + """
cells = {(i, j, k) for k in range(20) for i in range(-4, 4) for j in range(-2, 2) if i not in (-1, 0) or k < 3}
ob = model(cells, .04, leg)
bm = bmesh.new(); bm.from_mesh(ob.data)
bmesh.ops.delete(bm, geom=[f for f in bm.faces if all(v.co.z < .001 for v in f.verts)], context="FACES_ONLY")
bm.to_mesh(ob.data); bm.free()
assert part_legs(ob) > 0
assert not [p for p in ob.data.polygons if all(ob.data.vertices[i].co.z < .001 for i in p.vertices)], "the hem was capped"
""")

    def test_a_strip_goes_by_its_whole_length(self):
        self.probe(self.BLOCKS + """
# 9 cm of strip on an 80 cm body (limit 5.6): reached from its middle it is 4.5 cm either way, and it still stays
legs = {(i, j, k) for k in range(10, 90) for i in (-8, -7, 6, 7) for j in (0, 1)}
strip = {(i, j, 5) for i in (-1, 0) for j in range(-4, 5)}
ob = model(legs | strip, .01, lambda co: "shin.L" if co.x > 0 else "shin.R")
part_legs(ob)
assert any(v.co.z < .095 for v in ob.data.vertices)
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

bad, torn = set(), set()
seen = []
hands._colours = lambda ob: (None, None)
hands.find_hand = lambda ob, side, *a: {"centre": None, "normal": None, "side": side}
def cut(donor, theirs, name, faces):
    ob = bpy.data.objects.new(name, bpy.data.meshes.new(name)); ob["side"] = theirs["side"]; return ob
hands.cut_hand = cut
def fingers(piece, *a, **_):
    side = piece["side"]
    if side in torn:
        raise hands.TornHand("in pieces")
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
seen, bad, torn = [], set(), {1}
try:
    hands.graft(body, donor, {})
except Stop:
    pass
assert seen == [-1], seen                     # and a torn one is passed over the same way
bad = {-1}
try:
    hands.graft(body, donor, {})
except SystemExit as error:
    assert "in pieces" in str(error) and "found 2 finger" in str(error), error
else:
    raise AssertionError("a torn and a bad hand were accepted")

def lost(ob, side, *a):                       # colour finds no cuff: the wrist joint is asked for by name, or used for own hands
    raise SystemExit("hands: no cuff found")
asked = []
hands.find_hand = lost
hands.hand_at_wrist = lambda ob, side, *a: asked.append(side) or {"centre": None, "normal": None, "side": side, "length": 0.2}
from mathutils import Vector
src = {k + s: Vector((0, 0, z)) for k, z in (("wr", 0), ("el", 1)) for s in "LR"}
seen, bad, torn = [], set(), set()
try:
    hands.graft(body, donor, src, own_model=True)
except Stop:
    pass
assert len(asked) == 4 and seen, (asked, seen)
try:
    hands.graft(body, donor, src)
except SystemExit as error:
    assert "no cuff" in str(error)
else:
    raise AssertionError("another person's hands were cut at this body's wrist")
""")

    def test_a_crease_in_the_palm_is_hand_and_a_sleeve_is_not(self):
        self.probe("""
import sys
import numpy as np
sys.path.insert(0, "lib/blender")
import hands

n, m = 12, 40                                 # a strip of skin 1 cm apart, with a sleeve past row 30
at = lambda i, j: i * m + j
co = np.array([(0.01 * i, 0.01 * j, 0) for i in range(n) for j in range(m)])
ed = np.array([(at(i, j), at(i + 1, j)) for i in range(n - 1) for j in range(m)]
              + [(at(i, j), at(i, j + 1)) for i in range(n) for j in range(m - 1)])
flood = np.array([j < 30 for i in range(n) for j in range(m)])
crease = [at(5, 10), at(5, 11), at(6, 11)]
flood[crease] = False
assert hands._specks(ed, flood, co) == set(crease)
seen = set(np.nonzero(flood)[0].tolist())
assert not hands._close(ed, flood, co, seen, hands.MARKED) and not flood[crease].any()   # one crease beside a whole cuff
assert hands._close(ed, flood, co, seen) and flood[crease].all() and set(crease) <= seen
flood[crease] = True
patch = np.zeros(len(co), dtype=bool)         # skin's colour again on the sleeve: not joined to the hand
patch[[at(5, 35), at(5, 36)]] = True
got = hands._joined(ed, flood | patch, [at(0, 0)])
assert (got == flood).all()
""")

    def test_what_is_left_of_a_hand_goes_and_the_body_stays(self):
        self.probe("""
import sys
import bpy, bmesh
from mathutils import Vector, Matrix
sys.path.insert(0, "lib/blender")
import hands

bm = bmesh.new()
def cube(x, y=0.0):
    return bmesh.ops.create_cube(bm, size=0.01, matrix=Matrix.Translation((x, y, 0)))["verts"]
scrap, button, far = cube(0.05), cube(0.05, 0.03), cube(0.60)
band = cube(0.0)                              # a cuff band modelled on its own: it sits over the line of the cuff
big = bmesh.ops.create_grid(bm, x_segments=30, y_segments=30, size=0.02, matrix=Matrix.Translation((0.05, 0, 0)))["verts"]
touched = {scrap[0], far[0], band[0], big[0]}  # all but the button were joined to the old hand
assert hands._scraps(bm, [(Vector((0, 0, 0)), 0.18, Vector((1, 0, 0)))], touched=touched) == 8
assert not scrap[0].is_valid and all(v[0].is_valid for v in (button, far, band, big))
""")

    def test_two_hands_in_one_are_told_by_their_two_rows_of_fingers(self):
        self.probe("""
import sys
sys.path.insert(0, "lib/blender")
import hands

one = [(-0.03, 0.0, 0.0), (-0.01, 0.005, 0.0), (0.01, 0.006, 0.0), (0.03, 0.0, 0.0)]
assert not hands.two_rows(one, 0.18)
curled = [(-0.03, 0.0, 0.0), (-0.015, 0.05, 0.0), (0.01, 0.0, 0.0), (0.03, 0.0, 0.0)]  # one finger bent close beside another
assert not hands.two_rows(curled, 0.18)
fused = [(-0.11, 0.013, 0.013), (0.008, -0.035, -0.019), (0.043, 0.07, 0.059), (0.059, -0.051, -0.038)]  # measured on a real one
assert hands.two_rows(fused, 0.268)
""")

    def test_the_finger_finder_refuses_a_torn_hand(self):
        self.probe("""
import sys
import bpy, bmesh
sys.path.insert(0, "lib/blender")
import hands

bpy.ops.import_scene.gltf(filepath="tests/fixtures/blender-bare/nell_hands.glb")
ob = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
ob.data.transform(ob.matrix_world); ob.matrix_world.identity()
bm = bmesh.new(); bm.from_mesh(ob.data); bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-5); bm.to_mesh(ob.data); bm.free()
found = hands.find_hand(ob, 1)
piece = hands.cut_hand(ob, found, "hand", 9000)
whole = hands.find_fingers(piece, found["centre"], found["normal"])
assert len(whole["fingers"]) == 5, len(whole["fingers"])
bm = bmesh.new(); bm.from_mesh(piece.data)
past = [f for f in bm.faces if (f.calc_center_median() - found["centre"]).dot(found["normal"]) > 0.5 * found["length"]]
bmesh.ops.delete(bm, geom=past[::3], context="FACES_ONLY"); bm.to_mesh(piece.data); bm.free()
try:
    hands.find_fingers(piece, found["centre"], found["normal"])
except hands.TornHand:
    pass
else:
    raise AssertionError("a torn hand had its fingers found")
""")

    def test_a_cut_through_the_palm_is_told_from_a_wrist(self):
        self.probe("""
import sys
import numpy as np
sys.path.insert(0, "lib/blender")
import bpy, bmesh
from mathutils import Vector
import hands

n, m = 30, 60                                 # a flat arm 9 cm wide in 3 mm steps, the hand from row 20 to its end 12 cm on
at = lambda i, j: i * m + j
co = np.array([(0.003 * j, 0.003 * i, 0) for i in range(n) for j in range(m)])
ed = np.array([(at(i, j), at(i + 1, j)) for i in range(n - 1) for j in range(m)]
              + [(at(i, j), at(i, j + 1)) for i in range(n) for j in range(m - 1)]
              + [(at(i, j), at(i + 1, j + 1)) for i in range(n - 1) for j in range(m - 1)])
j_of = np.arange(n * m) % m
found = {"verts": j_of >= 20, "centre": (0.06, 0.045, 0), "normal": (1, 0, 0), "length": 0.12}
assert hands._torn_cut(co, ed, found) == 0
found["verts"][at(15, 45)] = False            # one dark point is a crease
assert hands._torn_cut(co, ed, found) < 0.3
for i in range(4, 26, 4):                     # streaks down every finger are a torn one
    found["verts"][[at(i, j) for j in range(35, 58)]] = False
assert hands._torn_cut(co, ed, found) > hands.TORN

bm = bmesh.new()                              # a sleeve cut at x = 0: its edge is folded back inside
bmesh.ops.create_cone(bm, cap_ends=False, segments=16, radius1=0.03, radius2=0.03, depth=0.1)
for v in bm.verts:
    v.co = Vector((v.co.z - 0.05, v.co.x, v.co.y))
assert hands._hem_cuff(bm, Vector((0, 0, 0)), Vector((1, 0, 0)), 0.03) == 16
assert not any(e.is_boundary for e in bm.edges if all(abs(v.co.x) < 1e-6 for v in e.verts))
assert max(v.co.x for v in bm.verts) < 1e-6
""")

    def test_a_coat_the_old_hand_is_fused_to_stays(self):
        self.probe("""
import sys
sys.path.insert(0, "lib/blender")
import bmesh
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree
import hands

bm = bmesh.new()                              # a sheet in 5 mm steps: the hand to y = 0.05, a crease in it, coat above
bmesh.ops.create_grid(bm, x_segments=20, y_segments=40, size=0.5, matrix=Matrix.Translation((0.06, 0.05, 0)) @ Matrix.Diagonal((0.1, 0.2, 1, 1)))
hand = {v for v in bm.verts if v.co.y < 0.05 and v.co.x > 0.03}
crease = {v for v in hand if abs(v.co.y) < 0.006}
skin = KDTree(len(hand - crease))
for i, v in enumerate(hand - crease):
    skin.insert(v.co, i)
skin.balance()
gone = hand - crease
beyond = hands._take_past(gone, Vector((0.03, 0, 0)), Vector((1, 0, 0)), skin)
assert crease <= gone and beyond > 0
assert max(v.co.y for v in gone) < 0.05 + hands.NEAR_SKIN + 0.001, max(v.co.y for v in gone)
assert all(v in hand or v.co.x > 0.03 for v in gone)
""")

    def test_a_torn_hand_is_refused_and_a_whole_one_passes(self):
        self.probe("""
import sys
import bpy, bmesh
from mathutils import Vector, Matrix
sys.path.insert(0, "lib/blender")
import hands

def made(break_it):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((0.09, 0, 0)) @ Matrix.Diagonal((0.18, 0.06, 0.02, 1)))
    bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=6, use_grid_fill=True)
    bm.normal_update()
    break_it(bm)
    me = bpy.data.meshes.new("hand"); bm.to_mesh(me); bm.free()
    return bpy.data.objects.new("hand", me)

def pinhole(bm):
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[max(bm.faces, key=lambda f: f.calc_center_median().x)], context="FACES_ONLY")
    tiny = [bm.verts.new((0.1 + x, 0.05, 0)) for x in (0, 0.0005)] + [bm.verts.new((0.1, 0.0505, 0))]
    bm.faces.new(tiny)

def holes(bm):
    top = [f for f in bm.faces if f.calc_center_median().x > 0.06 and f.normal.z > 0.9]
    out = top[::2]                            # every other face of the back of the hand: still one piece
    bmesh.ops.delete(bm, geom=out, context="FACES_ONLY")

def scrap(bm):
    bmesh.ops.create_cube(bm, size=0.005, matrix=Matrix.Translation((0.2, 0, 0)))

wrist, leaves = Vector((0, 0, 0)), Vector((1, 0, 0))
hands._check_skin(made(lambda bm: None), wrist, leaves)
hands._check_skin(made(pinhole), wrist, leaves)
for fault, says in ((holes, "of open edge"), (scrap, "detached from the wrist")):
    try:
        hands._check_skin(made(fault), wrist, leaves)
    except hands.TornHand as error:
        assert says in str(error), error
    else:
        raise AssertionError(f"{fault.__name__}: a torn hand was accepted")
""")


if __name__ == "__main__":
    unittest.main()
