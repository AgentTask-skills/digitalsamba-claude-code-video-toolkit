"""Run in Blender: a skin that stacks 24 masks must look the same packed, in Cycles and in Eevee. blender -b --factory-startup --python-exit-code 1 -P tests/blender_mask_pack.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib" / "blender"))
import bpy
import numpy as np
import mask_pack as pl

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=2)
ob = bpy.context.object
me = ob.data
mat = bpy.data.materials.new("Skin")
mat.use_nodes = True
me.materials.append(mat)
nt = mat.node_tree
xy = np.array([v.co[:2] for v in me.vertices])
last = None
for i in range(24):
    a = me.attributes.new(f"m{i}", "FLOAT", "POINT")
    a.data.foreach_set("value", ((.5 + .5 * np.sin(xy @ (i % 5 + 1, i % 7 - 3) + i)) / 24).astype("f"))
    n = nt.nodes.new("ShaderNodeAttribute")
    n.attribute_name = a.name
    if last:
        m = nt.nodes.new("ShaderNodeMath")
        nt.links.new(last, m.inputs[0])
        nt.links.new(n.outputs["Fac"], m.inputs[1])
        last = m.outputs[0]
    else:
        last = n.outputs["Fac"]
e = nt.nodes.new("ShaderNodeEmission")
nt.links.new(last, e.inputs[0])
nt.links.new(e.outputs[0], next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL").inputs[0])
sc = bpy.context.scene
cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
sc.collection.objects.link(cam)
cam.location = (0, 0, 3)
sc.camera = cam
sc.render.resolution_x = sc.render.resolution_y = 64
sc.view_settings.view_transform = "Raw"


def picture(engine):
    sc.render.engine = engine
    sc.cycles.samples = 16
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = str(Path(bpy.app.tempdir) / "p.png")
    try:
        bpy.ops.render.render(write_still=True)
    except RuntimeError as e:                               # what Eevee says about the unpacked skin
        print("PACK", str(e).strip().splitlines()[0])
    im = bpy.data.images.load(sc.render.filepath, check_existing=False)
    return np.array(im.pixels[:]).reshape(64, 64, 4)[8:-8, 8:-8, :3]


true = picture("CYCLES")
over = abs(picture("BLENDER_EEVEE") - true).max()
layers = pl.pack(ob)
after = [abs(picture(e) - true).max() for e in ("CYCLES", "BLENDER_EEVEE")]
print("PACK layers", layers, "worst difference: Eevee unpacked", round(float(over), 3), "packed Cycles, Eevee", [round(float(v), 3) for v in after])
assert max(after) < .02 and max(layers.values()) <= pl.MOST
