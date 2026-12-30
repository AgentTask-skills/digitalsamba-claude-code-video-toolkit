"""Hands with fingers for a fitted model (runs inside Blender, from fit_model.py).

Image-to-3D models come with whatever hands the picture had, and a puppet drawn with fists has mittens: one lump
on one bone, which can touch a door handle but not close on it. A second model made from the same picture with
the hands open gives fingers. This module takes only the hands from it and puts them on the fitted body:

  * a hand is found by colour and shape: the skin-coloured surface at the end of each arm, cut where the cuff
    starts (the wrist ring), on both models;
  * fingers are found by distance over the surface from the wrist: every fingertip is a peak of that distance,
    and a finger is what hangs off the palm above the web where it joins its neighbour. Each gets two bones
    (root to middle, middle to tip) and weights that bend it over a band, not a line;
  * the thumb is the finger that leaves the palm nearest the wrist; the others are named across the palm from it;
  * a hand goes on the arm it belongs to. Generators often draw the thumbs on the wrong side, which makes the
    hand at the end of the left arm a right hand: which it is shows in the order of thumb, fingers and palm,
    and it is seated on the arm of that side;
  * the hand is made as long as the body's own, moved so its wrist ring sits in the body's cuff, turned so it
    leaves the cuff the way the forearm points, and its texture is tinted to the body's own skin. The body's
    wrist joint goes to the middle of that ring, and the stub of arm inside the sleeve stays with the forearm.

What comes back is the joints of every finger and the palm's facing, for the rig (character.py) to build finger
bones on and to curl them: `open`, `relaxed`, `grip`, `point`, `fist`.
"""
from __future__ import annotations

import heapq
import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

D = bpy.data
NAMES = ("index", "middle", "ring", "little")


WRIST_BAND = 0.03  # m past the cuff over which a grafted hand's skin goes from the forearm to the hand
THUMB_SEAM = 3  # edges each side of the line where a thumb's skin meets the palm's, over which that step is spread


def _colours(ob):
    """Each vertex's colour from the model's texture (sRGB as stored), and the image."""
    me = ob.data
    img = next(n.image for n in me.materials[0].node_tree.nodes
               if n.type == "TEX_IMAGE" and n.outputs[0].links and n.outputs[0].links[0].to_socket.name == "Base Color")
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    loops = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", loops)
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    col = np.zeros((len(me.vertices), 3), dtype=np.float32)
    col[loops] = px[np.minimum(h - 1, (uv[:, 1] % 1 * h).astype(int)), np.minimum(w - 1, (uv[:, 0] % 1 * w).astype(int)), :3]
    return col, img


def _arrays(ob):
    me = ob.data
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    ed = np.empty(len(me.edges) * 2, dtype=np.int32)
    me.edges.foreach_get("vertices", ed)
    return co.reshape(-1, 3), ed.reshape(-1, 2)


BARE_REACH = 0.30  # skin running further than this from the fingertips (m) is a bare arm, not a hand in a cuff
BARE_WRIST_AT = None  # the fit's "hands": {"wrist": 0.21}: a bare arm's wrist this far up from the fingertips (m),
#                       for an arm whose narrowest slice is not its wrist (a leather ring on the wrist, a forearm
#                       that thins toward the elbow): the cut was 10 cm up the forearm and the hand a mitten


def _bare_wrist(co, far, flood, skin, col):
    """A hand on a bare arm (a vest top, a sleeveless dress): the skin runs on from the fingertips up to the
    shoulder, so there is no cuff to cut at. The cut is the wrist instead: the narrowest slice of the arm between
    a hand's length and a forearm's from the fingertips, across the line the hand and forearm make. Returns what
    find_hand returns, or None when the skin stops within a hand's reach (a cuff)."""
    tip = co[far].mean(axis=0)
    dist = np.linalg.norm(co - tip, axis=1)
    if dist[flood].max() < BARE_REACH:
        return None
    arm = flood & (dist < 0.40)  # the hand and the forearm
    P = co[arm]
    centre_all = P.mean(axis=0)
    axis = np.linalg.svd(P - centre_all, full_matrices=False)[2][0]
    if (centre_all - tip) @ axis < 0:
        axis = -axis  # from the fingertips toward the elbow
    t = (co - tip) @ axis
    slices = []
    for d in np.arange(0.09, 0.30, 0.005):
        slab = arm & (np.abs(t - d) < 0.006)
        if slab.sum() < 12:
            continue
        c = co[slab].mean(axis=0)
        rel = co[slab] - c
        radial = np.linalg.norm(rel - np.outer(rel @ axis, axis), axis=1)
        slices.append((float(np.median(radial)), c, slab, d))
    if not slices:
        return None
    # (a forearm can be as narrow for some centimetres above the wrist as at it, and which slice of that stretch
    # measures narrowest changes with the mesh: the wrist is the end of the stretch nearest the hand)
    narrow = min(sl[0] for sl in slices)
    *best, d_best = next(sl for sl in slices if sl[0] <= 1.05 * narrow)
    if BARE_WRIST_AT:
        *best, d_best = min(slices, key=lambda sl: abs(sl[3] - BARE_WRIST_AT))
    radius, centre, slab = best
    # (the skin's colour is read at the wrist, where the two models meet with nothing over the join: fingertips
    # are paler or pinker than a forearm, and matched by them the hand ends in a line of another colour)
    skin = np.median(col[slab], axis=0)
    normal = -axis  # the way the hand leaves the wrist
    hand = flood & (t < d_best + 0.15 * radius)
    length = float(((co[hand] - centre) @ normal).max())
    print(f"hands: a bare arm (skin runs {100 * dist[flood].max():.0f} cm from the fingertips), cut at the wrist "
          f"{100 * d_best:.1f} cm up from them, {100 * radius:.1f} cm across")
    return {"verts": hand, "centre": Vector(centre.tolist()), "normal": Vector(normal.tolist()), "radius": radius,
            "skin": skin, "length": length, "bare": True,
            "cut": Vector((tip + axis * (d_best + 0.15 * radius)).tolist())}


SAME_HANDS = (0.80, 1.25)  # a body's own model gives it hands of its own length: 24 fitted people came to 0.93 to 1.17


def _joined(ed, among, start) -> np.ndarray:
    """The points of `among` that the points `start` reach along the surface without leaving it."""
    nb = {}
    for a, b in ed[among[ed[:, 0]] & among[ed[:, 1]]]:
        nb.setdefault(int(a), []).append(int(b))
        nb.setdefault(int(b), []).append(int(a))
    reached = {int(i) for i in start if among[i]}
    stack = list(reached)
    while stack:
        for u in nb.get(stack.pop(), ()):
            if u not in reached:
                reached.add(u)
                stack.append(u)
    out = np.zeros(len(among), dtype=bool)
    out[list(reached)] = True
    return out


def _specks(ed, flood, co, most=0.05) -> set:
    """Marks inside the hand that are not skin's colour: a deep crease, a dark nail. Each is an island of the
    surface ringed by skin and under `most` across (m), where the sleeve runs on up the arm. Left out of the hand,
    their edges counted as the cuff's, and a carved palm full of creases had its cuff put in the middle of the palm."""
    touch = np.unique(ed[flood[ed[:, 0]] != flood[ed[:, 1]]])
    nb = {}
    for a, b in ed[~flood[ed[:, 0]] & ~flood[ed[:, 1]]]:
        nb.setdefault(int(a), []).append(int(b))
        nb.setdefault(int(b), []).append(int(a))
    done, out = set(), set()
    for v in touch[~flood[touch]]:
        if int(v) in done:
            continue
        patch, stack = {int(v)}, [int(v)]
        while stack:
            for u in nb.get(stack.pop(), ()):
                if u not in patch:
                    patch.add(u)
                    stack.append(u)
        done |= patch
        if np.ptp(co[list(patch)], axis=0).max() < most:
            out |= patch
    return out


MARKED = 0.40  # marks are closed where they are this share of the edge of the skin: 19 people came to 0.42 and up where
# they had moved the cuff, and 0.37 and under where they had not (there, closing them only disturbed good hands)


def _close(ed, flood, co, seen, over=0.0) -> bool:
    """Count the marks inside a hand as hand (in place), where they are more than `over` of the skin's edge."""
    marks = _specks(ed, flood, co)
    if not marks:
        return False
    is_mark = np.zeros(len(flood), dtype=bool)
    is_mark[list(marks)] = True
    cross = ed[flood[ed[:, 0]] != flood[ed[:, 1]]]
    inside = np.where(flood[cross[:, 0]], cross[:, 0], cross[:, 1])
    outside = np.where(flood[cross[:, 0]], cross[:, 1], cross[:, 0])
    if len(np.unique(inside[is_mark[outside]])) <= over * len(np.unique(inside)):
        return False
    seen |= marks
    flood[is_mark] = True
    return True


def _open_end(ob, flood, co, far):
    """The open edge of the hand's own surface on the side away from the fingertips."""
    count = {}
    for p in ob.data.polygons:
        for a, b in p.edge_keys:
            if flood[a] and flood[b]:
                count[a, b] = count.get((a, b), 0) + 1
    rim = np.array(sorted({v for e, n in count.items() if n == 1 for v in e}), dtype=int)
    if not len(rim):
        return rim
    from_tip = np.linalg.norm(co[rim] - co[far].mean(axis=0), axis=1)
    return rim[from_tip > 0.75 * from_tip.max()]


def _skin_from_tips(ob, side, col, hue_tol, light, closed=True):
    """The skin-coloured surface that runs up from one hand's fingertips, and what it was measured from."""
    co, ed = _arrays(ob)
    if col is None:
        col, _ = _colours(ob)
    x = co[:, 0] * side
    far = np.argsort(-x)[:400]  # the end of the arm is hand
    skin = np.median(col[far], axis=0)
    span = x.max()
    region = (x > 0.45 * span) & (co[:, 2] < co[far, 2].mean() + 0.45 * span)  # the forearm and hand, not the head
    # skin by hue, not brightness: the creases between fingers are dark skin, a cuff is another colour
    hue = col / np.maximum(col.sum(axis=1, keepdims=True), 1e-3)
    like = region & (np.linalg.norm(hue - skin / skin.sum(), axis=1) < hue_tol) & (col.sum(axis=1) > 0.25)
    if light > 0:
        like &= col.sum(axis=1) > light * float(skin.sum())
    # flood out from the fingertips over skin-coloured vertices: that stops at the cuff
    nb = {}
    for a, b in ed[like[ed[:, 0]] | like[ed[:, 1]]]:
        nb.setdefault(int(a), []).append(int(b))
        nb.setdefault(int(b), []).append(int(a))
    seen = set(int(i) for i in far if like[i])
    stack = list(seen)
    while stack:
        v = stack.pop()
        for u in nb.get(v, ()):
            if like[u] and u not in seen:
                seen.add(u)
                stack.append(u)
    flood = np.zeros(len(co), dtype=bool)
    flood[list(seen)] = True
    if closed:
        _close(ed, flood, co, seen)
    return co, ed, region, hue, skin, far, nb, seen, flood


def find_hand(ob, side: int, col=None, hue_tol: float = 0.1, light: float = 0.0) -> dict:
    """The hand on one side of a model standing in an A-pose (side 1 is +x, the character's left): which
    vertices it is, the middle of the ring where it meets the cuff, the ring's size, and the way the hand
    leaves the cuff. `hue_tol` is how near the fingertips' hue a vertex must be to count as skin: a sleeve of
    brown or tan wool is within 0.1 of skin (one was 0.07), and then the hand runs on up the sleeve. `light` is
    for a dark sleeve of skin's own hue (dark brown wool was 0.04 from pale skin, nearer than the skin's own
    spread): a vertex under that share of the fingertips' brightness is not skin, whatever its hue."""
    co, ed, region, hue, skin, far, nb, seen, flood = _skin_from_tips(ob, side, col, hue_tol, light, closed=False)
    col = _colours(ob)[0] if col is None else col
    bare = _bare_wrist(co, far, flood, skin, col)
    if bare is not None:
        return bare
    _close(ed, flood, co, seen, MARKED)
    ring = np.array([int(v) for v in seen if any(not flood[u] for u in nb.get(v, ()))])
    if len(ring) < 8:  # a hand modelled apart from its sleeve ends in an open edge, a little way up inside the cuff
        ring = _open_end(ob, flood, co, far)
    if len(ring) < 8:
        raise SystemExit(f"hands: no cuff found on the {'left' if side > 0 else 'right'} arm (the hand's colour "
                         "runs on up the arm): the hands are found where skin meets a sleeve")
    centre = co[ring].mean(axis=0)
    radius = float(np.median(np.linalg.norm(co[ring] - centre, axis=1)))
    # the way the hand leaves the cuff: from the middle of the sleeve's end to the middle of the ring (a plane
    # fitted to the ring itself is thrown by a ragged cuff)
    sleeve = ~flood & (np.linalg.norm(co - centre, axis=1) < 3 * radius)
    sleeve &= ((co - centre) @ (co[flood].mean(axis=0) - centre)) < 0
    normal = centre - co[sleeve].mean(axis=0)
    normal /= np.linalg.norm(normal)
    # the hand is everything past the ring's plane and near it, skin or crease, but not the cuff's own ragged
    # edge, which reaches past the ring
    reach = float(np.linalg.norm(co[flood] - centre, axis=1).max()) * 1.1
    cloth = np.median(hue[sleeve], axis=0)
    hand = ((co - centre) @ normal > -0.15 * radius) & (np.linalg.norm(co - centre, axis=1) < reach) & region
    hand &= np.linalg.norm(hue - cloth, axis=1) > 0.5 * np.linalg.norm(skin / skin.sum() - cloth)
    # and joined to the fingertips: a fleck of the sleeve that is nearer skin's colour than cloth's is not hand,
    # and taken with it leaves a hole in the cuff with the wrist showing through
    hand = _joined(ed, hand, far)
    length = float(((co[hand] - centre) @ normal).max())  # from the cuff to the furthest fingertip
    return {"verts": hand, "centre": Vector(centre.tolist()), "normal": Vector(normal.tolist()), "radius": radius,
            "skin": skin, "length": length}


def hand_at_wrist(ob, side: int, wrist: Vector, way: Vector, col=None, hue_tol: float = 0.1, light: float = 0.0) -> dict:
    """What find_hand returns, cut across the forearm at a wrist that is known (`way` is the way the forearm points).
    For a hand and a sleeve too alike for colour to say where one ends: a ruddy hand in a rust-red cuff."""
    co, ed, region, _, skin, far, _, _, flood = _skin_from_tips(ob, side, col, hue_tol, light)
    way = np.array(way.normalized())
    t = (co - np.array(wrist)) @ way
    past = _joined(ed, flood & region & (t > 0), far)  # (a tan patch sewn on the sleeve is skin's colour too)
    # (a joint up inside the sleeve has no skin at it: the hand then starts where its skin does)
    start = max(0.0, float(np.percentile(t[past], 1))) if past.any() else 0.0
    near = flood & (np.abs(t - start) < 0.012) & (np.linalg.norm(co - np.array(wrist) - start * way, axis=1) < 0.12)
    if near.sum() < 12 or past.sum() < 200:
        raise SystemExit(f"hands: no hand past the {'left' if side > 0 else 'right'} wrist joint")
    centre = co[near].mean(axis=0)
    rel = co[near] - centre
    radius = float(np.median(np.linalg.norm(rel - np.outer(rel @ way, way), axis=1)))
    return {"verts": past, "centre": Vector(centre.tolist()), "normal": Vector(way.tolist()), "radius": radius,
            "skin": skin, "length": float(((co[past] - centre) @ way).max())}


def seam_verts(ob) -> np.ndarray:
    """The vertices of a welded mesh that sit on a seam of its texture: those whose face corners do not all
    carry the same UV."""
    me = ob.data
    vi = np.empty(len(me.loops), dtype=np.int64)
    me.loops.foreach_get("vertex_index", vi)
    uv = np.empty(len(me.loops) * 2, dtype=np.float64)
    me.uv_layers.active.data.foreach_get("uv", uv)
    rows = np.unique(np.column_stack([vi, np.round(uv.reshape(-1, 2) * 65536)]).astype(np.int64), axis=0)
    return np.nonzero(np.bincount(rows[:, 0], minlength=len(me.vertices)) > 1)[0]


def reduce(ob, faces: int) -> int:
    """Thin a welded mesh to about `faces` faces without touching the seams of its texture. A generated model's
    texture is an atlas of hundreds of small islands, and an edge collapsed across the border of two leaves a
    face with corners in both: it is painted with whatever lies between them in the atlas, a shard of the wrong
    colour (by an eye, down the side of a finger). So the vertices on a seam are held out of the reduction and
    the faces come off the insides of the islands. Returns how many vertices were held."""
    if len(ob.data.polygons) <= faces:
        return 0
    held = seam_verts(ob)
    group = ob.vertex_groups.new(name="reduce")
    group.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    group.add([int(i) for i in held], 0.0, "REPLACE")
    mod = ob.modifiers.new("Decimate", "DECIMATE")
    mod.ratio = faces / len(ob.data.polygons)
    mod.vertex_group = group.name
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier=mod.name)
    ob.vertex_groups.remove(ob.vertex_groups["reduce"])
    return len(held)


def paint_lost(ob, was: dict) -> float:
    """The share of a reduced mesh's faces that are painted from the wrong part of the texture: the middle of
    each face is looked up in the texture where its own corners put it, and where the nearest point of the mesh
    as it was (`was`, from `surface`) had it. A face inside one island of the atlas agrees with the model to
    within its own size; a face left with corners in two islands reads from between them."""
    from mathutils.bvhtree import BVHTree
    me = ob.data
    n = len(me.polygons)
    if not n or any(p.loop_total != 3 for p in me.polygons):
        return 0.0
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    vi = np.empty(n * 3, dtype=np.int32)
    me.loops.foreach_get("vertex_index", vi)
    uv = np.empty(n * 6, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    P = co.reshape(-1, 3)[vi].reshape(n, 3, 3)
    mid, now = P.mean(axis=1), uv.reshape(n, 3, 2).mean(axis=1)
    size = np.linalg.norm(P - np.roll(P, 1, axis=1), axis=2).max(axis=1)  # each face's longest edge (m)
    tree = BVHTree.FromPolygons([tuple(v) for v in was["co"]], [tuple(t) for t in was["tris"]])
    hit = [tree.find_nearest(tuple(m)) for m in mid]
    at = np.array([h[0] for h in hit], dtype=np.float64)
    tri = np.array([h[2] for h in hit])
    a, b, c = (was["co"][was["tris"][tri, k]].astype(np.float64) for k in range(3))
    e1, e2, p = b - a, c - a, at - a
    d11, d12, d22 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
    p1, p2 = (p * e1).sum(1), (p * e2).sum(1)
    det = np.where(np.abs(d11 * d22 - d12 * d12) < 1e-20, 1e-20, d11 * d22 - d12 * d12)
    v, w = (d22 * p1 - d12 * p2) / det, (d11 * p2 - d12 * p1) / det
    then = was["uv"][tri, 0] * (1 - v - w)[:, None] + was["uv"][tri, 1] * v[:, None] + was["uv"][tri, 2] * w[:, None]
    # how much texture a metre of the model's surface covers (the middle value over its faces)
    A, U = was["co"][was["tris"]], was["uv"]
    per_m = float(np.median(np.linalg.norm(U[:, 1] - U[:, 0], axis=1)
                            / np.maximum(np.linalg.norm(A[:, 1] - A[:, 0], axis=1), 1e-7)))
    return float((np.linalg.norm(now - then, axis=1) > 2 * per_m * size + 2e-3).mean())


def surface(ob) -> dict:
    """A mesh's surface and paint as they are now (triangles, their UVs, the texture), to hold a reduced copy
    against with `paint_lost`."""
    me = ob.data
    n = len(me.polygons)
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    vi = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", vi)
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    start = np.empty(n, dtype=np.int32)
    me.polygons.foreach_get("loop_start", start)
    corners = start[:, None] + np.arange(3)[None, :]  # (a face with more corners is read by its first three)
    img = _colours(ob)[1]
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    return {"co": co.reshape(-1, 3), "tris": vi[corners], "uv": uv.reshape(-1, 2)[corners], "px": px.reshape(h, w, 4)}


class TornHand(ValueError):
    """A bad candidate can be skipped if the other hand is intact."""


TORN = 1.0          # open edges past the wrist, as a share of the hand's length: good hands came to 0 to 0.24, torn ones to 2.0 and 10.9
NEAR_SKIN = 0.02    # what is joined to a torn hand and this near its skin (m) is a crease or a shadow of it, and goes with it
ON_SKIN = 0.005    # a piece that nowhere stands further than this off the hand (m) lies on it
LOOSE_PIECE = 0.002  # a piece not joined to the wrist, as a share of the skin: stray triangles are 0.0001, lost finger parts 0.003 and up


def _torn_cut(co, ed, found) -> float:
    """How much of the cut runs through the palm and fingers and not the wrist, in hand lengths of edge: where colour
    lost part of the hand, taking it off the body leaves the rest of it behind."""
    keep = found["verts"]
    a, b = ed[keep[ed[:, 0]] != keep[ed[:, 1]]].T
    rim = np.zeros(len(co), dtype=bool)
    rim[np.where(keep[a], a, b)] = True
    rim &= (co - np.array(found["centre"])) @ np.array(found["normal"]) > 0.25 * found["length"]
    along = ed[rim[ed[:, 0]] & rim[ed[:, 1]]]
    return float(np.linalg.norm(co[along[:, 0]] - co[along[:, 1]], axis=1).sum()) / found["length"]


def _check_skin(hand, wrist, leaves):
    """Refuse a hand that came to pieces: five fingers found says nothing about holes in them. A pinhole or a stray
    triangle passes, as most generated hands have one."""
    bm = bmesh.new()
    try:
        bm.from_mesh(hand.data)
        if not bm.faces:
            raise TornHand("the cut left no skin")
        centre = min(bm.faces, key=lambda f: (f.calc_center_median() - wrist).length_squared)
        whole, seen, loose = sum(f.calc_area() for f in bm.faces), set(), 0.0
        for first in [centre, *bm.faces]:
            if first in seen:
                continue
            seen.add(first)
            piece, todo = [first], [first]
            while todo:
                for e in todo.pop().edges:
                    for f in e.link_faces:
                        if f not in seen:
                            seen.add(f)
                            piece.append(f)
                            todo.append(f)
            share = sum(f.calc_area() for f in piece) / whole
            if first is centre:
                main = {v for f in piece for v in f.verts}  # (a nail or a ring modelled on its own lies on this)
                skin = KDTree(len(main))
                for v in main:
                    skin.insert(v.co, v.index)
                skin.balance()
            elif share > LOOSE_PIECE and any(skin.find(v.co)[2] > ON_SKIN for f in piece for v in f.verts):
                loose += share
        if loose:
            raise TornHand(f"{100 * loose:.1f}% of its skin is in pieces detached from the wrist")
        along = {v: (v.co - wrist).dot(leaves) for v in bm.verts}
        length = max(along.values())
        broken = sum(e.calc_length() for e in bm.edges if not e.is_manifold and any(along[v] > 0.25 * length for v in e.verts))
        if broken > TORN * length:
            raise TornHand(f"{broken / length:.1f} hand lengths of open edge in the palm and fingers (at most {TORN})")
    finally:
        bm.free()


def cut_hand(ob, found: dict, name: str, faces: int):
    """A copy of one hand as its own object, the wrist closed with a cap, thinned to about `faces` faces."""
    new = ob.copy()
    new.data = ob.data.copy()
    new.name = name
    bpy.context.scene.collection.objects.link(new)
    bm = bmesh.new()
    bm.from_mesh(new.data)
    bm.verts.ensure_lookup_table()
    keep = found["verts"]
    kept = {v for v in bm.verts if keep[v.index]}
    if found.get("bare"):
        # (a hand on a bare arm is cut off with a plane: taken vertex by vertex, its wrist is the ragged edge of
        # whatever triangles ended there, and with no cuff over it that edge shows as shards round the wrist)
        at, normal, radius = found["cut"], found["normal"], found["radius"]
        near = [v for v in bm.verts if (v.co - at).length < 4 * radius]
        across = {f for v in near for f in v.link_faces}
        edges = {e for f in across for e in f.edges}
        cut = bmesh.ops.bisect_plane(bm, geom=[*near, *edges, *across], dist=1e-6, plane_co=at, plane_no=normal)
        kept |= {v for v in cut["geom_cut"] if isinstance(v, bmesh.types.BMVert)
                 and any(e.other_vert(v) in kept for e in v.link_edges)}
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in kept], context="VERTS")
    loose = [e for e in bm.edges if e.is_boundary]
    if loose:
        bmesh.ops.holes_fill(bm, edges=loose, sides=0)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bm.to_mesh(new.data)
    bm.free()
    reduce(new, faces)
    for poly in new.data.polygons:
        poly.use_smooth = True
    return new


def _geodesic(co, ed, start):
    nb = [[] for _ in range(len(co))]
    for a, b in ed:
        d = float(np.linalg.norm(co[a] - co[b]))
        nb[a].append((b, d))
        nb[b].append((a, d))
    g = np.full(len(co), np.inf)
    heap = [(0.0, int(v)) for v in start]
    for _, v in heap:
        g[v] = 0.0
    while heap:
        d, v = heapq.heappop(heap)
        if d > g[v]:
            continue
        for u, w in nb[v]:
            if d + w < g[u]:
                g[u] = d + w
                heapq.heappush(heap, (d + w, u))
    g[np.isinf(g)] = 0.0
    return g, nb


def split_webs(hand, wrist) -> bool:
    """Open three webs on a flat, outstretched hand with a free thumb and four joined fingertips."""
    # Project onto the flat of the hand. The widest direction across the fingertips
    # is the knuckle row. Measure it beyond the thumb, before the little finger ends.
    me = hand.data
    p = np.array([v.co for v in me.vertices]) - np.array(wrist)
    far = p[:, 0] * np.sign(wrist.x)
    if not len(far) or far.max() <= 0:
        return False
    u = p[far > 0.78 * far.max()].mean(0)
    u /= np.linalg.norm(u)
    h = p @ u
    length = h.max()
    band = p[h > 0.69 * length]
    if len(band) < 4:
        return False
    row = np.linalg.svd(band - band.mean(0), full_matrices=False)[2][0]
    v = row - u * (row @ u)
    if np.linalg.norm(v) < 1e-6:
        return False
    v /= np.linalg.norm(v)
    y = p @ v
    x = h / length
    edge = y[(x > 0.69) & (x < 0.76)]
    if len(edge) < 4:
        return False
    lo, hi = np.percentile(edge, [1, 99])
    pitch = (hi - lo) / 4
    if pitch < 1e-5:
        return False
    # Find the dips between tips. Allow a finger to splay slightly beyond the palm.
    dips = []
    for i in (1, 2, 3):
        at = lo + i * pitch
        places = at + np.linspace(-0.38, 0.38, 39) * pitch
        depth = [x[np.abs(y - q) < 0.075 * pitch].max(initial=0.53) for q in places]
        dip = places[np.argmin(depth + 0.10 * np.abs(places - at) / pitch)]
        dips.append((at, dip))
    # Cut narrow slots, using one nearby skin texel for the exposed inside faces.
    for at, dip in dips:
        a = u * (0.53 * length) + v * (at - (dip - at) * 0.7)
        b = u * (1.14 * length) + v * (dip + (dip - at) * 0.7)
        axis = Vector(b - a).normalized()
        normal = Vector(np.cross(u, v))
        bpy.ops.mesh.primitive_cube_add(size=2)
        tool = bpy.context.object
        tool.data.materials.append(me.materials[0])
        frame = Matrix([axis, normal.cross(axis), normal]).transposed().to_4x4()
        tool.matrix_world = Matrix.Translation(wrist + Vector((a + b) / 2)) @ frame
        tool.scale = (np.linalg.norm(b - a) / 2, pitch * .065, length)
        bpy.context.view_layer.update()
        uv = me.uv_layers.active
        near = min(me.loops, key=lambda l: (me.vertices[l.vertex_index].co - wrist - Vector(a)).length)
        tool.data.uv_layers.active.name = uv.name
        for loop in tool.data.uv_layers.active.data:
            loop.uv = uv.data[near.index].uv
        bpy.context.view_layer.objects.active = hand
        m = hand.modifiers.new("web", "BOOLEAN")
        m.object = tool
        m.operation = "DIFFERENCE"
        m.solver = "EXACT"
        bpy.ops.object.modifier_apply(modifier=m.name)
        bpy.data.objects.remove(tool, do_unlink=True)
        me = hand.data
        if not me.polygons or len(me.vertices) < len(p) // 2:
            return False
        # The boolean can add an empty slot. The graft expects one skin material.
        for face in me.polygons:
            face.material_index = 0
        while len(me.materials) > 1:
            me.materials.pop(index=len(me.materials) - 1)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.00015)
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(me)
    bm.free()
    me.update()
    return True


def two_rows(tips, length: float) -> bool:
    """Whether fingers of a hand `length` long stand in two rows, one behind the other. `tips` are (across the hand, tip out
    of the palm, root out of the palm), in order across. Two neighbours nearly in line with each other and a quarter of the
    hand apart in depth, at the tip and at the root: a finger curled beside a straight one parts at the tip only."""
    return any(b[0] - a[0] < 0.35 * length / 4 and abs(b[1] - a[1]) > 0.25 * length and abs(b[2] - a[2]) > ROWS_APART * length
               for a, b in zip(tips, tips[1:]))


ROWS_APART = 0.15


def find_fingers(hand, wrist: Vector, leaves: Vector, side_is: int | None = None, *, split=False, palm_start=False) -> dict:
    """The fingers of a cut hand, where it is: {"palm": the normal out of the palm, "axis": the way the fingers
    point from the wrist, "knuckles": the far end of the palm, "side": 1 for a left hand and -1 for a right,
    "fingers": [{"name", "joints": [root, mid, tip]}] with the thumb first, "weights": {bone: per-vertex}}.
    `side_is` says which hand it is (1 left, -1 right) where that is known from the arm it is on: the palm then
    faces the way that makes it that hand. Without it the palm is the side the thumb stands on, which a thumb
    held out level with the palm (a hand drawn nearer to life) gives either way."""
    if not palm_start:
        _check_skin(hand, wrist, leaves)
    co, ed = _arrays(hand)
    along = (co - np.array(wrist)) @ np.array(leaves.normalized())
    start = along < 0.012  # the wrist ring and the cap that closes it
    if palm_start:
        # A broad palm can hide a short thumb when the distance starts at the whole wrist.
        start = (along < .31 * along.max()) & (np.linalg.norm(co - np.array(wrist), axis=1) < .34 * along.max())
    g, nb = _geodesic(co, ed, np.nonzero(start)[0])
    top = float(g.max())
    # sweep down from the furthest point: a component is born at each peak and dies where it meets an older one
    order = np.argsort(-g)
    parent, birth, members, closed, fingers = {}, {}, {}, set(), []

    def root(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    for v in order:
        v = int(v)
        parent[v], birth[v], members[v] = v, float(g[v]), [v]
        for u, _ in nb[v]:
            if u not in parent:
                continue
            a, b = root(v), root(u)
            if a == b:
                continue
            old, young = (a, b) if birth[a] >= birth[b] else (b, a)
            level = float(g[v])
            if young not in closed and birth[young] - level > 0.10 * top:  # a finger ends here, at a web
                for r in (young, old):
                    if r not in closed and birth[r] - level > 0.10 * top:
                        fingers.append({"tip": birth[r], "root": level, "verts": list(members[r])})
                closed.add(old)  # what they have joined is palm from here down
            parent[young] = old
            members[old].extend(members[young])
            if young in closed:
                closed.add(old)
    fingers = [f for f in fingers if f["tip"] > 0.45 * top]  # (a bump by the wrist is not a finger)
    fingers = sorted(fingers, key=lambda f: f["root"])[:5]
    if split and len(fingers) == 4 and not palm_start:
        return find_fingers(hand, wrist, leaves, side_is, split=True, palm_start=True)
    if len(fingers) < 3:
        raise SystemExit(f"hands: found {len(fingers)} finger(s) on a hand: the hands model needs open hands with "
                         "the fingers apart")
    for f in fingers:
        v = np.array(f["verts"])
        f["tip_at"] = Vector(co[v[g[v] >= f["tip"] - 0.08 * (f["tip"] - f["root"])]].mean(axis=0).tolist())
    # The thumb's web is the deepest, so it is the first of them. On a hand drawn nearer to life the little
    # finger's web can be as deep (one came in at 6.3 cm from the wrist against the thumb's 7.1, of 17): where
    # the two deepest are within a tenth of the hand of each other, the thumb is the one that points away from
    # the rest (taken wrongly, the palm is read from the little finger and the hand is seated back to front).
    if len(fingers) >= 4 and fingers[1]["root"] - fingers[0]["root"] < 0.10 * top:
        def apart(i):
            others = [(f["tip_at"] - wrist).normalized() for f in fingers[2:]]  # (the fingers neither of them is)
            return (fingers[i]["tip_at"] - wrist).normalized().angle(sum(others, Vector()).normalized())
        if apart(1) > 1.5 * apart(0):
            fingers[0], fingers[1] = fingers[1], fingers[0]
            print("fit: hands, the little finger's web is as deep as the thumb's: the thumb is the finger that "
                  "points away from the others")
    thumb, rest = fingers[0], fingers[1:]
    # the way the fingers point, the palm's own facing (the thumb stands on the palm's side), and across the palm
    axis = (sum((f["tip_at"] for f in rest), Vector()) / len(rest) - wrist).normalized()
    is_thumb = np.zeros(len(co), dtype=bool)
    is_thumb[thumb["verts"]] = True
    palm_v = ~is_thumb & (((co - np.array(wrist)) @ np.array(axis)) < 0.5 * max((f["tip_at"] - wrist).dot(axis) for f in rest))
    centre = Vector(co[palm_v].mean(axis=0).tolist())
    _, _, vt = np.linalg.svd(co[palm_v][::max(1, palm_v.sum() // 2000)] - np.array(centre))
    normal = Vector(vt[2].tolist())
    normal = (normal - axis * normal.dot(axis)).normalized()
    if (thumb["tip_at"] - centre).dot(normal) < 0:
        normal = -normal
    across = axis.cross(normal).normalized()
    side = 1 if (thumb["tip_at"] - centre).dot(across) < 0 else -1  # which hand it is
    thumb_off = (thumb["tip_at"] - centre).dot(normal)
    if side_is and side != side_is:  # (the arm says which hand it is, so the palm is the other face)
        normal, across, side = -normal, -across, side_is
    # A generated hand is a mitten: its fingers are free only near the tips, and bending just the free part
    # closes nothing. So every finger bends from one knuckle line across the middle of the hand, and what lies
    # past that line belongs to the finger it is in line with (blended into its neighbours across the webs).
    h = (co - np.array(wrist)) @ np.array(axis)
    x = (co - np.array(wrist)) @ np.array(across)
    length = max((f["tip_at"] - wrist).dot(axis) for f in rest)
    knuckle = 0.5 * length
    for f in rest:
        f["x"], f["h"] = (f["tip_at"] - wrist).dot(across), (f["tip_at"] - wrist).dot(axis)
    rest.sort(key=lambda f: f["x"])
    gap = max(0.006, float(np.median(np.diff([f["x"] for f in rest])))) if len(rest) > 1 else 0.02
    def root_depth(f):
        own = np.array(f["verts"])
        low = own[h[own] <= np.percentile(h[own], 20)]
        return float(((co[low] - np.array(wrist)) @ np.array(normal)).mean())

    # A model made from views that do not agree (palms to the front, the hands edge on from the side) can come with both
    # hands in one: its fingers stand in two rows, one behind the other.
    if two_rows([(f["x"], (f["tip_at"] - wrist).dot(normal), root_depth(f)) for f in rest], length):
        raise SystemExit("hands: two fingers stand one behind the other: the model has two hands in one (its views did not agree "
                         "about the hands). Use another person's hands")
    for f in rest:
        near = ~is_thumb & (np.abs(x - f["x"]) < 0.5 * gap)
        own = np.array(f["verts"])
        low = own[h[own] <= np.percentile(h[own], 20)]
        foot_x, foot_h = float(x[low].mean()), float(h[low].mean())

        def slab(lo, hi):
            level = (h > lo) & (h < hi)
            here = near & level
            if not here.any():  # a finger fanned wide has no hand straight below its tip: follow its own line down
                lean = (f["x"] - foot_x) / max(1e-4, f["h"] - foot_h)
                line = foot_x + lean * (0.5 * (lo + hi) - foot_h)
                there = level & ~is_thumb
                if not there.any():
                    raise SystemExit("hands: no hand at the knuckles under a finger: the hands model needs open hands")
                here = there & (np.abs(x - line) < max(0.5 * gap, float(np.abs(x[there] - line).min()) + 0.004))
            return Vector(co[here].mean(axis=0).tolist())
        half = knuckle + 0.5 * (f["h"] - knuckle)
        f["joints"] = [slab(knuckle - 0.01, knuckle + 0.01), slab(half - 0.008, half + 0.008), f["tip_at"]]
    # The thumb is all of what stands off the palm under it, not only its free end: on a mitten the web between
    # thumb and palm is thick, so the free end starts half way up, and a thumb bent from there can't lie down
    # beside the fingers. Its root is where it leaves the palm's own surface.
    off = (co - np.array(wrist)) @ np.array(normal)
    x2 = (co - np.array(wrist)) @ np.array(axis.cross(normal))
    tx = (thumb["tip_at"] - wrist).dot(axis.cross(normal))
    flat_palm = ~is_thumb & (h > 0.15 * length) & (h < knuckle) & (np.abs(x2 - tx) > 0.03)
    level = float(np.percentile(off[flat_palm], 90)) if flat_palm.any() else 0.0
    stands = (off > level + 0.006) & (np.abs(x2 - tx) < 0.045) & (h < (thumb["tip_at"] - wrist).dot(axis) + 0.01)
    seen, stack = set(thumb["verts"]), list(thumb["verts"])
    while stack:
        v = stack.pop()
        for u, _ in nb[v]:
            if stands[u] and u not in seen:
                seen.add(u)
                stack.append(u)
    tv = np.array(sorted(seen))
    is_thumb[:] = False
    is_thumb[tv] = True
    low = tv[off[tv] < off[tv].min() + 0.012]
    foot = Vector(co[low].mean(axis=0).tolist())
    span = thumb["tip_at"] - foot
    t0 = np.clip((co[tv] - np.array(foot)) @ np.array(span) / span.length_squared, 0.0, 1.0)
    part = lambda lo, hi: Vector(co[tv[(t0 >= lo) & (t0 <= hi)]].mean(axis=0).tolist())  # noqa: E731
    thumb["joints"] = [foot, part(0.45, 0.58), thumb["tip_at"]]
    thumb["name"] = "thumb"
    rest.sort(key=lambda f: abs(f["x"] - (thumb["tip_at"] - wrist).dot(across)))
    for f, name in zip(rest, NAMES):
        f["name"] = name
    rest = sorted(rest[:len(NAMES)], key=lambda f: f["x"])
    # The palm's facing, for the rig: square to the row of knuckles. A generated hand is cupped, and a plane
    # through the whole palm leans up to 30 degrees from that row, so a hand laid "palm down" by it lies tilted.
    if len(rest) >= 3:
        roots = np.array([f["joints"][0] for f in rest])
        roots = roots - roots.mean(axis=0)
        roots -= np.outer(roots @ np.array(axis), np.array(axis))
        row = Vector(np.linalg.svd(roots)[2][0].tolist())
        row = row if row.dot(across) > 0 else -row
        normal = row.cross(axis).normalized()
    smooth = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))  # noqa: E731
    weights = {"hand": np.ones(len(co), dtype=np.float32)}
    on = np.where(is_thumb, 0.0, smooth((h - (knuckle - 0.015)) / 0.03))  # past the knuckle line
    xs = np.array([f["x"] for f in rest])
    shares = np.ones((len(rest), len(co)), dtype=np.float32)
    for i, f in enumerate(rest):  # across the palm: all of the finger in line, sharing the webs with its neighbours
        share = shares[i]
        if i > 0:
            share = np.where(x < xs[i], np.clip((x - xs[i - 1]) / (xs[i] - xs[i - 1]), 0, 1), share)
        if i < len(rest) - 1:
            share = np.where(x >= xs[i], np.clip((xs[i + 1] - x) / (xs[i + 1] - xs[i]), 0, 1), share)
        shares[i] = share
    # A finger's free part is its own, all of it: shared by where it lies across the hand, the side of a free
    # finger that faces its neighbour went half with the neighbour, and a pointing finger left a sheet of its
    # skin behind with the curled ones. Where the fingers are free from the knuckles that is most of the finger;
    # on a mitten it is the tips. The step at each web is spread over a few edges.
    for i, f in enumerate(rest):
        shares[:, f["verts"]] = 0.0
        shares[i, f["verts"]] = 1.0
    free = np.zeros(len(co), dtype=bool)
    for f in rest:
        free[f["verts"]] = True
    for _ in range(3):
        total = np.zeros_like(shares)
        count = np.zeros(len(co), dtype=np.float32)
        for a_, b_ in ((0, 1), (1, 0)):
            np.add.at(total, (slice(None), ed[:, a_]), shares[:, ed[:, b_]])
            np.add.at(count, ed[:, a_], 1.0)
        mean = total / np.maximum(count, 1.0)
        shares = np.where(free[None, :] | (count == 0), shares, mean)  # (the free part stays whole; the web under it takes the step)
    for i, f in enumerate(rest):
        share = shares[i]
        far = smooth(((h - knuckle) / max(1e-4, f["h"] - knuckle) - 0.4) / 0.2)
        weights[f["name"] + ".a"] = (on * share * (1 - far)).astype(np.float32)
        weights[f["name"] + ".b"] = (on * share * far).astype(np.float32)
    weights["hand"] = (1 - on).astype(np.float32)
    lift = smooth(t0 / 0.14)
    far = smooth((t0 - 0.42) / 0.2)
    a, b_ = np.zeros(len(co), dtype=np.float32), np.zeros(len(co), dtype=np.float32)
    a[tv], b_[tv] = lift * (1 - far), lift * far
    weights["thumb.a"], weights["thumb.b"] = a, b_
    weights["hand"][tv] = 1 - lift
    if THUMB_SEAM:
        # The thumb's side lies on the palm, and there its skin met the palm's in one edge: all thumb on one
        # end, all palm on the other, and that edge stretched 6 to 9 times when the thumb moved. The step is
        # spread over a few edges each side of that line.
        rounds = THUMB_SEAM
        near = np.zeros(len(co), dtype=bool)
        cross = is_thumb[ed[:, 0]] != is_thumb[ed[:, 1]]
        near[ed[cross].ravel()] = True
        for _ in range(rounds):
            grow = near.copy()
            grow[ed[near[ed[:, 0]], 1]] = True
            grow[ed[near[ed[:, 1]], 0]] = True
            near = grow
        names_ = list(weights)
        stack_ = np.stack([weights[k] for k in names_])
        for _ in range(rounds * 2):
            total = np.zeros_like(stack_)
            count = np.zeros(len(co), dtype=np.float32)
            for a_, b2 in ((0, 1), (1, 0)):
                np.add.at(total, (slice(None), ed[:, a_]), stack_[:, ed[:, b2]])
                np.add.at(count, ed[:, a_], 1.0)
            stack_ = np.where(near[None, :], (stack_ + total) / (1.0 + count), stack_)
        for k, w_ in zip(names_, stack_):
            weights[k] = w_.astype(np.float32)
        a, b_ = weights["thumb.a"], weights["thumb.b"]
    # the wrist bends over a band past the cuff (3 cm: over 2, a hand's roll in a gesture stretched it 5 times),
    # and the stub of arm that sits inside the sleeve stays with the forearm: turned with the hand, it comes
    # out through the cloth when the wrist bends
    arm = (1 - smooth(along / WRIST_BAND)).astype(np.float32)
    for name in weights:
        weights[name] = weights[name] * (1 - arm)
    weights["fore"] = arm
    laid = lay_thumb(hand, co, ed, wrist, axis, normal, thumb, rest, knuckle, length, a + b_)
    return {"palm": normal, "axis": axis, "knuckles": wrist + axis * knuckle + normal * (centre - wrist).dot(normal),
            "side": side, "weights": weights, "thumb": laid, "thumb_off": thumb_off / max(length, 1e-4),
            # (how far the fingers' middle joints stand behind the line from root to tip, as a share of the
            # hand's length: fingers curl toward the palm, so this is over 0 when the palm is read right)
            "curl": -sum((f["joints"][1] - (f["joints"][0] + f["joints"][2]) / 2).dot(normal) for f in rest)
            / max(1, len(rest)) / max(length, 1e-4),
            # (thumb first, then index to little whichever hand it is: across the palm a right hand runs the other way)
            "fingers": [{"name": f["name"], "joints": f["joints"]}
                        for f in [thumb] + sorted(rest, key=lambda f: NAMES.index(f["name"]))]}


THUMB_STRETCH_LIMIT = 3.0  # an edge of the thumb's web stretched more than this by laying the thumb in has torn
THUMB_SPREAD_TO = 2.0  # laying the thumb in is spread over more of the web until no edge is stretched past this
THUMB_DEPTH = 0.08  # how far the thumb's root lies out of the palm, as a share of the hand's length (wrist to tip)
THUMB_DEPTH_LIMIT = 0.20  # the fit fails if the root still stands further off than this share


def thumb_depth(thumb_root: Vector, rest: list, normal: Vector) -> float:
    """How far the thumb's root stands out of the palm: off the plane through the other fingers' roots, along
    the palm's facing (a hand's own thumb lies just in front of the palm, beside the first finger)."""
    plane = sum(f["joints"][0].dot(normal) for f in rest) / len(rest)
    return thumb_root.dot(normal) - plane


def lay_thumb(hand, co, ed, wrist: Vector, axis: Vector, normal: Vector, thumb: dict, rest: list, knuckle: float,
              length: float, held) -> dict:
    """Bring a generated mitt's thumb in to the palm. A generator makes the thumb stand off the palm on a thick
    wedge of flesh (its root about 40% of the hand's length out of the palm, the wrist as deep as it is wide),
    and a hand like that rests on its thumb on a table and has to tip its fingers down 45 degrees to reach a
    keyboard. So what stands in front of the palm is pressed in towards it: the thumb moves whole until its
    root lies just in front of the first finger, the wedge under it is thinned evenly (nothing folds), and the
    change fades out towards the cuff ring, so the hand still fills the sleeve, and stops at the knuckles, so
    the fingers do not move. `held` is each vertex's weight on the thumb's bones. Changes the mesh and the
    thumb's joints; returns the depth before and after and the most an edge was stretched and squashed."""
    before = thumb_depth(thumb["joints"][0], rest, normal)
    target = THUMB_DEPTH * length
    out = {"depth_before": before, "depth": before, "length": length, "stretch": 1.0, "squash": 1.0, "spread": 0}
    if before <= target:
        return out
    w_, a_, n_ = np.array(wrist), np.array(axis), np.array(normal)
    plane = sum(f["joints"][0].dot(normal) for f in rest) / len(rest) - wrist.dot(normal)
    h = (co - w_) @ a_
    off = (co - w_) @ n_ - plane  # out of the palm, from the knuckles' plane
    smooth = lambda t: np.clip(t, 0, 1) ** 2 * (3 - 2 * np.clip(t, 0, 1))  # noqa: E731
    # nothing moves that is no further out than the fingers' own fronts (so the fingers keep their thickness),
    # and what is further out comes in by its share of the way to the root (an even squash, nothing folds)
    front = float(np.percentile(off[(h > knuckle + 0.15 * (length - knuckle)) & (held < 0.05)], 98))
    w = np.clip((off - front) / max(1e-4, before - front), 0, 1)
    w *= smooth((h - 0.05 * knuckle) / (0.6 * knuckle))  # none at the cuff ring, all from part way up the palm
    w = np.maximum(w, held)  # the thumb moves whole
    made = np.linalg.norm(co[ed[:, 0]] - co[ed[:, 1]], axis=1)

    def pressed(w):
        new = co - np.outer(w * (before - target), n_)
        return new, np.linalg.norm(new[ed[:, 0]] - new[ed[:, 1]], axis=1) / np.maximum(made, 1e-6)

    new, ratio = pressed(w)
    # A thumb that was made near the palm has a thin web and no wedge to thin: the thumb moves whole, the skin
    # beside its root hardly at all, and the edges between them are pulled to several times their length (the
    # web folds over itself, a torn patch at the thumb's root). So the move is spread out over the skin round
    # the thumb, each vertex taking the mean of its neighbours, until no edge is stretched past THUMB_SPREAD_TO.
    # The cuff ring and the fingers past the knuckles still do not move, and the thumb still moves whole.
    stays = smooth((h - 0.05 * knuckle) / (0.6 * knuckle)) * (1 - smooth((h - knuckle) / (0.25 * (length - knuckle))))
    count = np.zeros(len(co))
    np.add.at(count, ed[:, 0], 1)
    np.add.at(count, ed[:, 1], 1)
    rounds = 0
    while np.percentile(ratio, 99.9) > THUMB_SPREAD_TO and rounds < 60:
        for _ in range(5):
            total = np.zeros(len(co))
            np.add.at(total, ed[:, 0], w[ed[:, 1]])
            np.add.at(total, ed[:, 1], w[ed[:, 0]])
            w = np.maximum(held, np.minimum(stays, total / np.maximum(count, 1)))
        new, ratio = pressed(w)
        rounds += 1
    out["spread"] = rounds
    hand.data.vertices.foreach_set("co", new.astype(np.float32).ravel())
    hand.data.update()
    thumb["joints"] = [j - normal * (before - target) for j in thumb["joints"]]
    thumb["tip_at"] = thumb["joints"][2]
    out.update(depth=thumb_depth(thumb["joints"][0], rest, normal),
               stretch=float(np.percentile(ratio, 99.9)), squash=float(1 / max(1e-6, np.percentile(ratio, 0.1))))
    return out


def tint(hand_img, was, want):
    """Tint the hands' texture so its skin (`was`, a colour) comes out as the body's (`want`)."""
    w, h = hand_img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    hand_img.pixels.foreach_get(px)
    px = px.reshape(-1, 4)
    px[:, :3] = np.clip(px[:, :3] * (np.array(want) / np.maximum(np.array(was), 1e-3)), 0, 1)
    hand_img.pixels.foreach_set(px.ravel())
    hand_img.update()
    hand_img.pack()


TINT_LIMIT = 1.5  # the most the hands' skin is brightened or darkened, per channel, to match the body's
NOT_SKIN = 0.45  # a texel this far from skin's hue toward grey (0 skin, 1 no colour at all) is not skin
UNPAINTED = 0.3  # a texel under this share of skin's brightness is not skin either: the atlas's own ground


def skin_only(pieces, hand_img, skin) -> float:
    """Paint out what is not skin in the texture the hands use. A model generated from a picture of open hands
    has the picture's background baked into the sides of the fingers and the webbing between them, where the
    picture showed background: grey streaks down every finger once the hand is on an arm. Every texel inside a
    face of the hands whose hue is nearer no colour than skin's becomes skin, as light or dark as it was.
    So does a texel far darker than any crease (the cap that closes a wrist and the odd sliver of a finger are
    painted from the atlas's unpainted ground, near black: flecks at the cuff and a dark nick on a finger).
    Returns the share of the hands' texels that were painted."""
    w, h = hand_img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    hand_img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    skin = np.array(skin, dtype=np.float32)
    hue0, grey = skin / max(float(skin.sum()), 1e-3), np.full(3, 1 / 3, dtype=np.float32)
    line = grey - hue0
    if float(line @ line) < 1e-4:  # (skin with no colour of its own: nothing to tell it from grey by)
        return 0.0
    seen = painted = moved = 0
    for piece in pieces:
        me = piece.data
        uv = np.empty(len(me.loops) * 2, dtype=np.float32)
        me.uv_layers.active.data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2) % 1 * (w, h)
        across = []
        for poly in me.polygons:
            if poly.loop_total != 3:
                continue
            a, b, c = uv[poly.loop_start:poly.loop_start + 3]
            x0, x1 = int(min(a[0], b[0], c[0])), int(max(a[0], b[0], c[0])) + 1
            y0, y1 = int(min(a[1], b[1], c[1])), int(max(a[1], b[1], c[1])) + 1
            if x1 - x0 > 96 or y1 - y0 > 96:  # (a face across two islands of the atlas: a cap, not skin)
                across.append(poly.index)
                continue
            ys, xs = np.mgrid[y0:min(y1 + 1, h), x0:min(x1 + 1, w)]
            det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(det) < 1e-9:  # (a face painted from one point of the atlas: that point, if it is unpainted)
                yy, xx = min(h - 1, int(a[1])), min(w - 1, int(a[0]))
                if px[yy, xx, :3].sum() < UNPAINTED * float(skin.sum()):
                    px[max(0, yy - 1):yy + 2, max(0, xx - 1):xx + 2, :3] = skin * 0.6
                continue
            l1 = ((b[1] - c[1]) * (xs + 0.5 - c[0]) + (c[0] - b[0]) * (ys + 0.5 - c[1])) / det
            l2 = ((c[1] - a[1]) * (xs + 0.5 - c[0]) + (a[0] - c[0]) * (ys + 0.5 - c[1])) / det
            inside = (l1 > -0.35) & (l2 > -0.35) & (l1 + l2 < 1.35)  # (and a texel's width round it: filtering)
            if not inside.any():
                continue
            tile = px[y0:y0 + inside.shape[0], x0:x0 + inside.shape[1], :3]
            total = tile.sum(axis=2)
            t = ((tile / np.maximum(total[..., None], 1e-3) - hue0) @ line) / float(line @ line)
            off = inside & (((t > NOT_SKIN) & (total > 0.1)) | (total < UNPAINTED * float(skin.sum())))
            seen += int(inside.sum())
            painted += int(off.sum())
            if off.any():
                tile[off] = skin * np.clip(total[off] / float(skin.sum()), 0.6, 1.05)[:, None]
        # A face across two islands shows whatever lies between them in the atlas, often its unpainted ground:
        # the cap that closes the wrist (dark flecks in the cuff) and the odd sliver of a finger (a dark nick).
        # Each is painted from one texel of plain skin instead, a little shaded.
        if across:
            at = np.minimum((h - 1, w - 1), uv[:, ::-1].astype(int))
            plain = int(np.argmin(np.abs(px[at[:, 0], at[:, 1], :3] - 0.85 * skin).sum(axis=1)))
            flat = np.empty(len(me.loops) * 2, dtype=np.float32)
            me.uv_layers.active.data.foreach_get("uv", flat)
            flat = flat.reshape(-1, 2)
            for i in across:
                poly = me.polygons[i]
                flat[poly.loop_start:poly.loop_start + 3] = flat[plain]
            me.uv_layers.active.data.foreach_set("uv", flat.ravel())
            moved += len(across)
    if moved:
        print(f"fit: hands, {moved} faces were painted from between two patches of the texture (the wrist's cap, "
              "slivers): now plain skin")
    hand_img.pixels.foreach_set(px.ravel())
    hand_img.update()
    return painted / max(1, seen)


def _mirrored(piece, theirs: dict, found: dict):
    """A hand, its wrist and its fingers, mirrored left to right through the wrist: the other hand of the pair."""
    new = piece.copy()
    new.data = piece.data.copy()
    bpy.context.scene.collection.objects.link(new)
    c = theirs["centre"]
    m = Matrix.Translation(c) @ Matrix.Scale(-1, 4, Vector((1, 0, 0))) @ Matrix.Translation(-c)
    new.data.transform(m)
    new.data.flip_normals()
    new.data.update()
    flip = lambda v: Vector((-v.x, v.y, v.z))  # noqa: E731
    return (new, {**theirs, "normal": flip(theirs["normal"])},
            {**found, "palm": flip(found["palm"]), "axis": flip(found["axis"]), "knuckles": m @ found["knuckles"],
             "side": -found["side"],
             "fingers": [{"name": f["name"], "joints": [m @ j for j in f["joints"]]} for f in found["fingers"]]})


def flatten(piece, centre: Vector, radius: float) -> int:
    """Smooth a lump off a hand: the vertices within `radius` of a point are drawn to the mean of their
    neighbours until the skin lies as a membrane across where the lump stood (what is further away holds still).
    Returns how many vertices moved."""
    co, ed = _arrays(piece)
    loose = np.linalg.norm(co - np.array(centre), axis=1) < radius
    if not loose.any():
        return 0
    for _ in range(400):
        total, count = np.zeros_like(co), np.zeros(len(co))
        np.add.at(total, ed[:, 0], co[ed[:, 1]])
        np.add.at(total, ed[:, 1], co[ed[:, 0]])
        np.add.at(count, ed[:, 0], 1)
        np.add.at(count, ed[:, 1], 1)
        mean = total / np.maximum(count, 1)[:, None]
        co[loose] = mean[loose]
    piece.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
    piece.data.update()
    return int(loose.sum())


def _hand_weights(weights):
    """Keep the original cutoff and split a whole vertex among the surviving bones."""
    kept = {name: np.where(values > 1e-3, values, 0.0) for name, values in weights.items()}
    totals = np.sum(list(kept.values()), axis=0, dtype=np.float64)
    if not np.all(np.isfinite(totals) & (totals > 0)):
        raise ValueError("A hand vertex has no usable bone weights")
    return {name: values / totals for name, values in kept.items()}


def graft(body, donor, src: dict, faces: int = 9000, scale: float | None = None, tuck: float = 0.012,
          lumps=(), hue_tol: float = 0.1, donor_hue_tol: float | None = None, light: float = 0.0,
          donor_light: float | None = None, side_from_arm: bool = False, split_fingers: bool = False, own_model: bool = False,
          at_wrist: bool = False, broad=None):
    """Replace the body's hands with the donor's. `src` is the body's joints (source_joints). Returns the fingers
    of each side ({"L": {...}, "R": {...}}, in the body's space) and the hand objects, to join to the body once
    it is weighted. Each `tip` joint moves to the knuckles: the hand bone is the palm, and the fingers go on
    from it. The donor's hand is made as long as the body's own (cuff to fingertip, the mean of its two
    hands, so the pair match): a second generation of the same character at the same height still comes with
    hands half as long again, and everything the rig measures off a hand (the desk, the keys, how far apart
    two hands type) follows its size. `scale` sets the donor's scale by hand instead (a ragged cuff is too
    rough a measure to size a hand by, so the cuff's width is only printed). `lumps` are places to smooth flat on
    both hands, for a nub the generator left: (along the fingers, out of the palm, across, radius) in cm on the
    fitted hand, from the middle of the knuckle row, with the back of the hand negative out of the palm. Across
    is read on the hand that was kept as it was made (the fit prints which), and mirrored for the other. `at_wrist` cuts
    the body's own hands off at the wrist joint and not where its skin meets the cuff. `broad` is (across, through) for
    a borrowed hand: how many times wider and thicker it is made for its length (a thin man's hands on a square one)."""
    body_col, _ = _colours(body)
    donor_col, donor_img = _colours(donor)
    cut, why = [], None
    told = (hue_tol if donor_hue_tol is None else donor_hue_tol, light if donor_light is None else donor_light)
    # The body's own model gives it its hands, so the two must be as long. Where they are not, colour has lost the
    # cuff (a ruddy hand in a rust-red sleeve): both are cut at the wrist joint instead.
    def by_joint(ob, side, col, tol, lit):
        sd = "L" if side > 0 else "R"
        return hand_at_wrist(ob, side, src["wr" + sd], src["wr" + sd] - src["el" + sd], col, tol, lit)

    def by_colour(ob, side, *how):
        try:
            return find_hand(ob, side, *how)
        except SystemExit as error:
            if not own_model:
                raise
            print(f"fit: {error}. Cut at the wrist joint instead")
            return by_joint(ob, side, *how)

    own = {side: (by_joint if at_wrist else by_colour)(body, side, body_col, hue_tol, light) for side in (1, -1)}
    given = {side: by_colour(donor, side, donor_col, *told) for side in (1, -1)}
    # (a bare arm has no cuff to lose, and its clean cut across the wrist would be lost)
    if own_model and not any(h.get("bare") for h in [*own.values(), *given.values()]):
        alike = sum(h["length"] for h in own.values()) / sum(h["length"] for h in given.values())
        if not SAME_HANDS[0] < alike < SAME_HANDS[1]:
            print(f"fit: hands, by colour the body's own are {alike:.2f} of the same hands' length: cut at the wrist joint instead")
            own = {side: by_joint(body, side, body_col, hue_tol, light) for side in (1, -1)}
            given = {side: by_joint(donor, side, donor_col, *told) for side in (1, -1)}
    torn = []
    for side in (1, -1):
        theirs = given[side]
        piece = None
        try:
            piece = cut_hand(donor, theirs, "hand_piece", faces)
            if split_fingers and not split_webs(piece, theirs["centre"]):
                raise TornHand("opening the webs lost the palm")
            found = find_fingers(piece, theirs["centre"], theirs["normal"], side if side_from_arm else None,
                                 split=split_fingers)
        except TornHand as error:
            torn.append(f"{'left' if side > 0 else 'right'} hand torn: {error}")
            print(f"fit: skipped {torn[-1]}")
            if piece is not None:
                D.objects.remove(piece, do_unlink=True)
            continue
        except SystemExit as error:  # (one good hand is enough: the better one is used on both arms)
            why = error
            print(f"fit: skipped hand {side}, {error}")
            D.objects.remove(piece, do_unlink=True)
            continue
        if split_fingers and len(found["fingers"]) != 5:
            print(f"fit: skipped hand {side}, found {len(found['fingers'])} digits after opening the webs")
            D.objects.remove(piece, do_unlink=True)
            continue
        # how well formed it is: fingers that point the same way as each other (a splayed hand can't close on a bar)
        ways = [(f["joints"][2] - f["joints"][0]).normalized() for f in found["fingers"][1:]]
        found["form"] = len(ways) + sum(a.dot(b) for i, a in enumerate(ways) for b in ways[i + 1:]) / max(1, len(ways) * (len(ways) - 1) / 2)
        cut.append((piece, theirs, found))
    # Generators draw hands badly: a thumb on the wrong side, fingers splayed on one hand and not the other. So
    # the better formed of the two is used for both arms: as it is on the arm it belongs to (which hand it is
    # shows in the order of thumb, fingers and palm), and mirrored on the other. The two hands then match.
    if not cut and torn:
        message = "hands: " + ". ".join(torn + ([str(why).removeprefix("hands: ")] if why is not None else [])) + ". No intact donor. Check cuff colours or use another hands model."
        print("fit: FAIL " + message, flush=True)
        raise SystemExit(message)
    if not cut and why is not None:
        raise why
    if not cut:
        raise SystemExit("hands: neither hand has five digits after opening the webs")
    best = max(cut, key=lambda c: c[2]["form"])
    laid = best[2]["thumb"]  # (the hand's length is wrist to fingertip, so the depth reads the same at any size)
    print(f"fit: hands, thumb root {100 * laid['depth'] / laid['length']:.0f}% of the hand's length out of the palm "
          f"(made {100 * laid['depth_before'] / laid['length']:.0f}%), edges stretched {laid['stretch']:.2f}x and "
          f"squashed {laid['squash']:.2f}x at most"
          + (f" (the move spread over the web in {laid['spread']} rounds)" if laid["spread"] else ""))
    if laid["depth"] > THUMB_DEPTH_LIMIT * laid["length"]:
        print(f"fit: FAIL hands, the thumb's root stands {100 * laid['depth'] / laid['length']:.0f}% of the hand's "
              f"length off the palm (limit {100 * THUMB_DEPTH_LIMIT:.0f}%): the hand will rest on its thumb")
    if laid["stretch"] > THUMB_STRETCH_LIMIT:
        print(f"fit: FAIL hands, laying the thumb in stretched an edge of its web {laid['stretch']:.1f}x (limit "
              f"{THUMB_STRETCH_LIMIT:.0f}x): the skin there folds over itself and shows as a torn patch at the "
              "thumb's root in a close shot. Make the open-hands model again with the thumb nearer the palm")
    for piece, _t, _f in cut:
        if piece is not best[0]:
            D.objects.remove(piece)
    cut = [best if best[2]["side"] == side else _mirrored(*best) for side in (1, -1)]
    print(f"fit: hands, both from the model's {'left' if best[1]['centre'].x > 0 else 'right'}-arm hand, which is a "
          f"{'left' if best[2]['side'] > 0 else 'right'} hand (form {best[2]['form']:.2f})"
          + (", as the arm says" if side_from_arm else "")
          + f"; thumb {100 * best[2]['thumb_off']:.0f}% off the palm, fingers curled {100 * best[2]['curl']:.1f}%")
    if not side_from_arm and (best[2]["side"] > 0) != (best[1]["centre"].x > 0) and abs(best[2]["thumb_off"]) < 0.10:
        # (read off the thumb, the hand is the other arm's: right for a generator's slip, wrong for a thumb held
        # out level with the palm, which reads as on either side of it)
        print(f"fit: WARN hands, the hand on the {'left' if best[1]['centre'].x > 0 else 'right'} arm reads as the "
              f"other hand (its thumb stands {100 * abs(best[2]['thumb_off']):.0f}% of the hand's length off the "
              'palm): if the model\'s hands are on the right arms, put "side_from_arm": true in the fit\'s hands')
    out, pieces, skins, old, cuts = {}, [], [], np.zeros(len(body.data.vertices), dtype=bool), []
    measured = 0.5 * (own[1]["length"] + own[-1]["length"]) / best[1]["length"]
    print(f"fit: hands, the body's own are {50 * (own[1]['length'] + own[-1]['length']):.1f} cm from cuff to "
          f"fingertip and the donor's {100 * best[1]['length']:.1f} cm: "
          + (f"scaled {measured:.2f}x to match" if scale is None else
             f"scaled {scale:.2f}x as the fit says ({measured:.2f}x would match)"))
    scale = measured if scale is None else scale
    # the wrist joint goes where the hand meets the cuff, the same on both sides (the mean of the two rings,
    # one mirrored): read off a still by hand it lands some centimetres up the sleeve or inside the hand, and
    # then the sleeve folds where there is no joint, or the hand turns about its knuckles
    ring = (own[1]["centre"] + Vector((-own[-1]["centre"].x, own[-1]["centre"].y, own[-1]["centre"].z))) / 2
    moved = (ring - src["wrL"]).length
    for side, sd in ((1, "L"), (-1, "R")):
        src["wr" + sd] = Vector((ring.x * side, ring.y, ring.z))
    print(f"fit: hands, the wrist joint moved {100 * moved:.1f} cm from where the fit put it to the middle of the cuff")
    body_co, body_ed = _arrays(body)
    hems = []
    for (piece, theirs, found), (side, sd) in zip(cut, ((1, "L"), (-1, "R"))):
        mine = own[side]
        forearm = (src["wr" + sd] - src["el" + sd]).normalized()
        turn = theirs["normal"].rotation_difference(forearm).to_matrix().to_4x4()
        # and turned about its own length so the palm faces the leg, as a hand hangs: generators leave the
        # palms facing forward or up, which reads as hands put on the wrong way round
        way, palm = turn.to_3x3() @ found["axis"], turn.to_3x3() @ found["palm"]
        flat = lambda v: (v - way * v.dot(way)).normalized()  # noqa: E731
        now, want = flat(palm), flat(Vector((-side, 0, 0)))
        turn = Matrix.Rotation(math.atan2(now.cross(want).dot(way), now.dot(want)), 4, way) @ turn
        size = Matrix.Scale(scale, 4)
        if broad:
            size = size @ Matrix.Scale(broad[0], 4, found["axis"].cross(found["palm"]).normalized()) @ Matrix.Scale(broad[1], 4, found["palm"])
        m = Matrix.Translation(mine["centre"] - forearm * tuck) @ turn @ size @ Matrix.Translation(-theirs["centre"])
        piece.data.transform(m)
        if at_wrist:  # (another's wrist in this cuff leaves a gap that shows the room: its end goes on up the sleeve)
            start = mine["centre"] - forearm * tuck
            for v in piece.data.vertices:
                rel = v.co - start
                if rel.dot(forearm) < 0.010:
                    aside = rel - forearm * rel.dot(forearm)
                    v.co = start + aside * max(1.0, 0.58 * mine["radius"] / max(1e-4, theirs["radius"] * scale)) - forearm * 0.05
        piece.data.update()
        piece.name = "hand_" + sd
        for name, w in _hand_weights(found["weights"]).items():
            group = piece.vertex_groups.new(name=f"{name}.{sd}")
            for i in np.nonzero(w > 0)[0]:
                group.add([int(i)], float(w[i]), "REPLACE")
        spin = turn.to_3x3()
        if lumps:
            way, palm = (spin @ found["axis"]).normalized(), (spin @ found["palm"]).normalized()
            across = way.cross(palm) * (1 if found["side"] == best[2]["side"] else -1)  # (a mirrored hand's is mirrored)
            roots = [m @ f["joints"][0] for f in found["fingers"][1:]]
            row = sum(roots, Vector()) / len(roots)
            for a_, o_, x_, r_ in lumps:
                moved = flatten(piece, row + (way * a_ + palm * o_ + across * x_) * 0.01, r_ * 0.01)
                print(f"fit: hands, {sd} a lump smoothed flat ({moved} vertices within {r_} cm)")
        src["tip" + sd] = m @ found["knuckles"]
        out[sd] = {"palm": list(spin @ found["palm"]), "axis": list(spin @ found["axis"]),
                   "fingers": [{"name": f["name"], "joints": [m @ j for j in f["joints"]]} for f in found["fingers"]]}
        skins.append((mine["skin"], theirs["skin"]))
        if mine.get("bare"):  # (no cuff over the join: `seal` closes the arm's end onto the hand, once it has weights)
            piece["bare_cut"] = [*mine["cut"], *mine["normal"], mine["radius"]]
            cuts.append((mine["cut"], mine["normal"], mine["radius"], None))
        if not mine.get("bare") and _torn_cut(body_co, body_ed, mine) > TORN:
            # Colour excludes patches of the old palm and fingers. Bisect just
            # inside the cuff and remove the entire connected distal surface.
            normal, radius = mine["normal"], mine["radius"]
            at = mine["centre"] - normal * (0.22 * radius)
            skin = KDTree(int(mine["verts"].sum()))
            for i, at_skin in enumerate(body_co[mine["verts"]]):
                skin.insert(at_skin, i)
            skin.balance()
            cuts.append((at, normal, radius, skin))
            hems.append((sd, at, normal, radius))
            piece["trimmed_cuff"] = True
            old |= mine["verts"] & (((body_co - np.array(at)) @ np.array(normal)) > 1e-5)
        else:
            old |= mine["verts"]
        pieces.append(piece)
        print(f"fit: hands, {sd} {len(found['fingers'])} fingers ({', '.join(f['name'] for f in found['fingers'])}), "
              f"{len(piece.data.polygons)} faces, wrist {mine['radius'] * 100:.1f} cm against the donor's "
              f"{theirs['radius'] * 100:.1f} cm")
    grey = skin_only(pieces, donor_img, np.mean([s[1] for s in skins], axis=0))
    print(f"fit: hands, {100 * grey:.2f}% of their texture was not skin's colour (background baked between the "
          "fingers) and was painted skin")
    was, want = np.mean([s[1] for s in skins], axis=0), np.mean([s[0] for s in skins], axis=0)
    gain = want / np.maximum(was, 1e-3)
    if own_model:
        pass  # (one model, one paint: read at other points the same skin gave a gain that turned the hands pink)
    elif gain.max() > TINT_LIMIT or gain.min() < 1 / TINT_LIMIT:
        # (two generations of one character have near the same skin: a gain this big means the donor's skin was
        # read off something else, a sleeve of a colour near skin's, and applied it turns the hands white or black)
        print(f"fit: WARN hands, the donor's skin read as {np.round(was, 3).tolist()} against the body's "
              f"{np.round(want, 3).tolist()}: a tint of {np.round(gain, 2).tolist()} would wash the hands out, so they "
              "keep their own colour")
    else:
        tint(donor_img, was, want)
    bm = bmesh.new()  # the body loses its own hands
    bm.from_mesh(body.data)
    bm.verts.ensure_lookup_table()
    gone = {v for v in bm.verts if old[v.index]}
    for at, normal, radius, skin in cuts:
        # a bare arm is cut across with a plane, so its end is a clean ring: taking the hand's vertices away
        # leaves the edge of whatever triangles straddled the wrist, a ragged ring with nothing over it
        near = [v for v in bm.verts if (v.co - at).length < 4 * radius]
        faces = {f for v in near for f in v.link_faces}
        edges = {e for f in faces for e in f.edges}
        bmesh.ops.bisect_plane(bm, geom=[*near, *edges, *faces], dist=1e-6, plane_co=at, plane_no=normal)
        beyond = _take_past(gone, at, normal, skin)
        if beyond:
            print(f"fit: WARN hands, the old hand is joined to something past the cuff that is not hand ({beyond} edges): "
                  "that stays, with a hole where the hand was")
    # Run after every graft, including a borrowed donor. A nearby button or
    # other unrelated small island never touched the removed hand.
    touched = {e.other_vert(v) for v in gone for e in v.link_edges if e.other_vert(v) not in gone}
    bmesh.ops.delete(bm, geom=list(gone), context="VERTS")
    left = _scraps(bm, [(own[side]["centre"], own[side]["length"], own[side]["normal"]) for side in (1, -1)], touched=touched)
    if left:
        print(f"fit: hands, {left} vertices of the old hands were left in loose scraps: removed")
    for sd, at, normal, radius in hems:
        count = _hem_cuff(bm, at, normal, radius)
        print(f"fit: hands, {sd} folded {count} edges in at the trimmed cuff")
    bm.to_mesh(body.data)
    bm.free()
    return out, pieces


def _take_past(gone, at, normal, skin=None) -> int:
    """Add to `gone` what is joined to it past the plane of a cut: the creases and flecks that were not skin's colour.
    With `skin` (a tree of the old hand's own points) only what is near it, since a hand can be fused to a coat or hold a
    cup. Returns how many edges led on to such a thing."""
    past = lambda v: (v.co - at).dot(normal) > 1e-5 and (v.co - at).length < 0.3  # noqa: E731
    stack, beyond = [v for v in gone if past(v)], 0
    while stack:
        v = stack.pop()
        for e in v.link_edges:
            u = e.other_vert(v)
            if u in gone or not past(u):
                continue
            if skin and skin.find(u.co)[2] > NEAR_SKIN:
                beyond += 1
                continue
            gone.add(u)
            stack.append(u)
    return beyond


def _hem_cuff(bm, at, normal, radius):
    """Turn a cut sleeve edge back inside the wrist. Give the return the
    same UVs as the outer cloth, one edge at a time across atlas seams."""
    rim = [e for e in bm.edges if e.is_boundary and
           all(abs((v.co - at).dot(normal)) < 1e-5 and (v.co - at).length < 4 * radius for v in e.verts)]
    if not rim:
        return 0
    uv = bm.loops.layers.uv.active
    inner = {v: bm.verts.new(at + 0.4 * (v.co - at) - normal * (0.12 * radius))
             for v in {v for e in rim for v in e.verts}}
    for e in rim:
        outer = e.link_loops[0]
        a, b = outer.vert, outer.link_loop_next.vert
        folded = bm.faces.new([b, a, inner[a], inner[b]])
        folded.material_index = outer.face.material_index
        folded.smooth = True
        if uv:
            for corner in folded.loops:
                src = outer if corner.vert in (a, inner[a]) else outer.link_loop_next
                corner[uv].uv = src[uv].uv
    return len(rim)


def _scraps(bm, hands, most=400, touched=None) -> int:
    """Remove what is left of a hand taken off: small loose pieces, all of them past the cuff
    and within the hand's reach (a cuff band or a watch modelled on its own has its near edge behind that line, and stays)
    (the cloth-coloured creases of a palm stay behind when it goes by colour, and float by the new one)."""
    seen, gone = set(), []
    for first in bm.verts:
        if first in seen:
            continue
        piece, stack = [first], [first]
        seen.add(first)
        while stack:
            for e in stack.pop().link_edges:
                for u in e.verts:
                    if u not in seen:
                        seen.add(u)
                        piece.append(u)
                        stack.append(u)
        if len(piece) >= most or (touched is not None and touched.isdisjoint(piece)):
            continue
        if any(all((v.co - at).length < 1.1 * reach and (v.co - at).dot(way) > 0 for v in piece) for at, reach, way in hands):
            gone += piece
    bmesh.ops.delete(bm, geom=gone, context="VERTS")
    return len(gone)


SEAL_BAND = 0.03  # how far up a bare arm from its cut the skin is drawn in to meet the hand (m)


def seal(body, pieces) -> list:
    """Close the end of a bare arm onto the hand that was put in it (after the body has its weights, before the
    hands are joined to it). A hand in a cuff is tucked up the sleeve and the cloth hides the join; a bare arm
    ends in an open ring a few millimetres wider than the donor's wrist, with the hand's stub loose inside it.
    Each vertex of that ring goes to the nearest point of the hand's skin and takes the weights the hand has
    there, so the join stays shut when the wrist bends; the arm above it follows, less and less, over
    SEAL_BAND. Returns, for each bare arm, the widest gap between ring and hand before and after (m)."""
    names = {g.index: g.name for g in body.vertex_groups}
    out = []
    for piece in pieces:
        if "bare_cut" not in piece.keys():
            continue
        c = list(piece["bare_cut"])
        at, normal, radius = Vector(c[:3]), Vector(c[3:6]), c[6]
        to_piece = piece.matrix_world.inverted() @ body.matrix_world
        back = to_piece.inverted()
        up = lambda v: -(v.co - at).dot(normal)  # noqa: E731  (how far up the arm from the cut)
        band = [v for v in body.data.vertices if -1e-4 < up(v) < SEAL_BAND and (v.co - at).length < 4 * radius]
        ring = [v for v in band if up(v) < 1e-4]
        if len(ring) < 6:
            continue
        move, takes, before = {}, {}, 0.0
        tree, ring_at = KDTree(len(ring)), [v.index for v in ring]
        # the hand is cut across on the arm's own plane, so it has a ring of vertices where the arm ends, and
        # its stub above that is drawn in to half its width: a donor's wrist is not the arm's shape, and where
        # it was the wider its end stood over the arm like the cuff of a glove
        bm = bmesh.new()
        bm.from_mesh(piece.data)
        p_at, p_no = to_piece @ at, (to_piece.to_3x3() @ normal).normalized()
        bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces], dist=1e-6, plane_co=p_at, plane_no=p_no)
        flat = lambda v: abs((v.co - p_at).dot(p_no)) < 1e-5  # noqa: E731
        on = [v.co.copy() for v in bm.verts if flat(v)]
        middle = sum(on, Vector()) / max(1, len(on))
        dv = bm.verts.layers.deform.verify()
        gname = {g.index: g.name for g in piece.vertex_groups}
        rim = [(back @ e.verts[0].co, back @ e.verts[1].co, *({gname[k]: w for k, w in v[dv].items()} for v in e.verts))
               for e in bm.edges if flat(e.verts[0]) and flat(e.verts[1])]
        for v in bm.verts:
            rise = -(v.co - p_at).dot(p_no)
            if rise > 1e-5:
                out_ = (v.co - middle) - p_no * (v.co - middle).dot(p_no)
                v.co = v.co - out_ * 0.5
        bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
        bm.to_mesh(piece.data)
        bm.free()
        piece.data.update()
        for i, v in enumerate(ring):  # (onto the hand's own ring: the nearest point of its rim, edge by edge)
            best = None
            for a, b, wa, wb in rim:
                t = max(0.0, min(1.0, (v.co - a).dot(b - a) / max((b - a).length_squared, 1e-12)))
                d = (a.lerp(b, t) - v.co).length
                if best is None or d < best[0]:
                    best = (d, a.lerp(b, t), {k: wa.get(k, 0.0) * (1 - t) + wb.get(k, 0.0) * t for k in set(wa) | set(wb)})
            before = max(before, best[0])
            move[i], takes[i] = best[1] - v.co, best[2]
            tree.insert(v.co, i)
        tree.balance()
        plan = []
        for v in band:
            _co, i, _d = tree.find(v.co)
            k = 1 - up(v) / SEAL_BAND
            plan.append((v.index, i, max(0.0, k) ** 2 * (3 - 2 * max(0.0, k))))
        for index, i, k in plan:
            v = body.data.vertices[index]
            v.co = v.co + move[i] * k
            own = {names[g.group]: g.weight for g in v.groups}
            for name in set(own) | set(takes[i]):
                if name not in body.vertex_groups:
                    body.vertex_groups.new(name=name)
                    names = {g.index: g.name for g in body.vertex_groups}
                body.vertex_groups[name].add([index], own.get(name, 0.0) * (1 - k) + takes[i].get(name, 0.0) * k, "REPLACE")
        after = max(min((a.lerp(b, max(0.0, min(1.0, (body.data.vertices[k].co - a).dot(b - a) / max((b - a).length_squared, 1e-12))))
                         - body.data.vertices[k].co).length for a, b, _wa, _wb in rim) for k in ring_at)
        out.append((before, after))
    body.data.update()
    return out


def blend_bare_wrist(body, joints, sd):
    """Spread wrist rotation over the exposed forearm and palm after joining the two meshes.
    Keep the sum of the two weights at every vertex so the fingers retain their own share.
    """
    wrist = Vector(joints["wr" + sd])
    axis = wrist - Vector(joints["el" + sd])
    width = 0.20 * axis.length
    if width < 1e-6:
        raise ValueError(f"Cannot blend wrist {sd} with a zero length forearm")
    axis.normalize()
    fore, hand = (body.vertex_groups[name + "." + sd] for name in ("fore", "hand"))
    indices = (fore.index, hand.index)
    count = 0
    for v in body.data.vertices:
        d = (v.co - wrist).dot(axis)
        if abs(d) > width:
            continue
        total = sum(g.weight for g in v.groups if g.group in indices)
        if total < 0.001:
            continue
        t = 0.5 + 0.5 * d / width
        t = t * t * (3 - 2 * t)
        fore.add([v.index], total * (1 - t), "REPLACE")
        hand.add([v.index], total * t, "REPLACE")
        count += 1
    return count


def join(body, pieces) -> int:
    """The hands become part of the body mesh (a second material: their own texture). On a bare arm the two
    meet with nothing over the join, and they are still two surfaces there: each shades by its own normals, so
    the light breaks along the ring and the join shows as a line however well the colours match. The vertices
    of both on the ring are given one normal between them (the mean of those within a few millimetres), and
    the mesh keeps those normals. Returns how many vertices were given a shared normal."""
    cuts = [(Vector(list(p["bare_cut"])[:3]), Vector(list(p["bare_cut"])[3:6]), list(p["bare_cut"])[6])
            for p in pieces if "bare_cut" in p.keys()]
    for o in bpy.context.view_layer.objects:
        o.select_set(o in pieces or o is body)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    if not cuts:
        return 0
    me = body.data
    normals = [v.normal.copy() for v in me.vertices]
    ring = [v.index for v in me.vertices
            if any(abs((v.co - at).dot(no)) < RING_NEAR and (v.co - at).length < 4 * radius for at, no, radius in cuts)]
    tree = KDTree(len(ring))
    for i, index in enumerate(ring):
        tree.insert(me.vertices[index].co, i)
    tree.balance()
    shared = {}
    for index in ring:
        total = Vector()
        for _co, i, _d in tree.find_range(me.vertices[index].co, RING_SHARE):
            total += me.vertices[ring[i]].normal
        if total.length > 1e-6:
            shared[index] = total.normalized()
    for index, n in shared.items():
        normals[index] = n
    me.normals_split_custom_set_from_vertices([tuple(n) for n in normals])
    me.update()
    return len(shared)


RING_NEAR = 0.0015   # a vertex this near a bare arm's cut plane (m) is on the ring where arm and hand meet
RING_SHARE = 0.004   # and shares its normal with the ring's vertices within this (m)
