"""Packed masks must draw the same picture. blender -b --factory-startup --python-exit-code 1 -P tests/blender_mask_pack.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib" / "blender"))
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import mask_pack as pl  # noqa: E402


def skin(masks, colours=0, shift=0., group=False, noise=False, pbr=False):
    """A plain sheet whose material adds up its layers."""
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=2)
    ob = bpy.context.object
    mat = bpy.data.materials.new("Skin")
    mat.use_nodes = True
    ob.data.materials.append(mat)
    fill(ob.data, masks, shift)
    nt = home = mat.node_tree
    if group:
        nt = bpy.data.node_groups.new("Inside", "ShaderNodeTree")
        nt.interface.new_socket("Out", in_out="OUTPUT", socket_type="NodeSocketFloat")
    outs = []
    for i in range(masks + colours):
        n = nt.nodes.new("ShaderNodeAttribute")
        n.attribute_name = f"m{i}" if i < masks else f"c{i}"
        if i >= masks:
            ob.data.attributes.new(n.attribute_name, "FLOAT_COLOR", "POINT")
        outs.append(n.outputs["Fac"] if i < masks else n.outputs["Color"])
    if noise:
        outs.append(nt.nodes.new("ShaderNodeTexNoise").outputs[0])
    if pbr:                                                 # a texture and a normal map on one UV map cost two
        pic = nt.nodes.new("ShaderNodeTexImage")
        pic.image = bpy.data.images.new("Pic", 4, 4)
        bump = nt.nodes.new("ShaderNodeNormalMap")
        outs += [pic.outputs[0], bump.outputs[0]]
    last = outs[0]
    for out in outs[1:]:
        m = nt.nodes.new("ShaderNodeMath")
        nt.links.new(last, m.inputs[0])
        nt.links.new(out, m.inputs[1])
        last = m.outputs[0]
    if group:
        nt.links.new(last, nt.nodes.new("NodeGroupOutput").inputs[0])
        g = home.nodes.new("ShaderNodeGroup")
        g.node_tree = nt
        last = g.outputs[0]
    e = home.nodes.new("ShaderNodeEmission")
    home.links.new(last, e.inputs[0])
    home.links.new(e.outputs[0], next(n for n in home.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
    return ob


def fill(me, masks, shift=0.):
    xy = np.array([v.co[:2] for v in me.vertices])
    for i in range(masks):
        a = me.attributes.new(f"m{i}", "FLOAT", "POINT")
        a.data.foreach_set("value", ((.5 + .5 * np.sin(xy @ (i % 5 + 1, i % 7 - 3) + i + shift)) / 24).astype("f"))


def picture(ob, engine):
    sc = bpy.context.scene
    for o in bpy.data.objects:
        o.hide_render = o.type == "MESH" and o != ob
    for name in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if engine == "EEVEE" else ("CYCLES",):
        try:
            sc.render.engine = name
            break
        except TypeError:                                   # 4.2 to 4.4 call it BLENDER_EEVEE_NEXT
            continue
    sc.cycles.samples = 16
    sc.render.filepath = str(Path(bpy.app.tempdir) / "p.png")
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(sc.render.filepath, check_existing=False)
    return np.array(im.pixels[:]).reshape(64, 64, 4)[8:-8, 8:-8, :3]


def off(ob, true):
    return [round(float(abs(picture(ob, e) - true).max()), 3) for e in ("CYCLES", "EEVEE")]


def refused(ob):
    before = len(ob.data.attributes), len(ob.active_material.node_tree.nodes)
    try:
        pl.pack(ob)
    except RuntimeError as e:
        assert before == (len(ob.data.attributes), len(ob.active_material.node_tree.nodes)), "changed before it refused"
        return str(e)
    raise AssertionError("an impossible material was let through")


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
sc.collection.objects.link(cam)
cam.location = (0, 0, 3)
sc.camera = cam
sc.render.resolution_x = sc.render.resolution_y = 64
sc.view_settings.view_transform = "Raw"
sc.render.image_settings.file_format = "PNG"

# Two sheets with their own masks share one material. One mask link is muted and has to stay so.
one = skin(24)
two = skin(1)
two.data.attributes.remove(two.data.attributes["m0"])
two.data.materials[0] = one.active_material
fill(two.data, 20, 1.3)
mask = next(n for n in one.active_material.node_tree.nodes if n.type == "ATTRIBUTE" and n.attribute_name == "m5")
mask.outputs["Fac"].links[0].is_muted = True
true = [picture(o, "CYCLES") for o in (one, two)]
print("PACK before, Cycles and EEVEE", off(one, true[0]))
layers = pl.pack(one)
print("PACK layers", layers, "after", off(one, true[0]), "the other sheet", off(two, true[1]))
assert max(off(one, true[0]) + off(two, true[1])) < .02
assert not pl.pack(two)

# The edge: 14 layers draw, 15 do not.
edge = skin(4, 13)
assert pl.pack(edge) == {edge.active_material.name: 14}
assert off(edge, picture(edge, "CYCLES"))[1] < .02
print("PACK refuses", refused(skin(4, 14)))
print("PACK refuses", refused(skin(24, group=True)))
print("PACK refuses", refused(skin(1, 13, noise=True)))
print("PACK refuses", refused(skin(4, 12, pbr=True)))
for fits, n in ((skin(4, 11, pbr=True), 14), (skin(4, 12, noise=True), 14)):
    assert pl.pack(fits) == {fits.active_material.name: n}
    assert off(fits, picture(fits, "CYCLES"))[1] < .02
print("PACK done")
