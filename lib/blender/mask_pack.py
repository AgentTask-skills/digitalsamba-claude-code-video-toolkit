"""Pack plain point masks four to a colour layer, so EEVEE can draw a material that stacks many of them.

EEVEE gives one material 14 vertex layers (measured in Blender 5.3). Past that the shader fails to compile and the whole
surface renders magenta. Cycles draws the same material correctly, so a finished film can pass while every quick preview
fails. How it was found: docs/blender/discoveries/eevee-mask-limit.md
"""
import bpy
import numpy as np

MOST = 14
GENERATED = ("generated 1", "generated 2")      # the Generated output costs two, a texture with nothing in Vector one
FREE = ("TEX_WHITE_NOISE", "TEX_ENVIRONMENT")    # these cost nothing with nothing in Vector


def _reads(tree, seen=()):
    """(node, layer) for every vertex layer a node tree draws with, node groups included. A chain that never reaches the
    output, or sits behind a muted link, is counted although EEVEE drops it."""
    for n in tree.nodes:
        if n.mute or (n.outputs and not any(o.is_linked for o in n.outputs)):
            continue
        if n.type == "GROUP" and n.node_tree and n.node_tree not in seen:
            yield from ((None, layer) for _, layer in _reads(n.node_tree, (*seen, n.node_tree)))
        elif n.type == "ATTRIBUTE" and n.attribute_type == "GEOMETRY":
            yield n, n.attribute_name
        elif n.type == "VERTEX_COLOR":
            yield n, n.layer_name
        elif n.type == "UVMAP":
            yield n, n.uv_map or "default UV"
        elif n.type == "NORMAL_MAP":
            if n.space == "TANGENT":                        # a layer of its own, beside the UV map it follows
                yield n, "tangent of " + (n.uv_map or "default UV")
        elif n.type == "TANGENT":
            yield n, "tangent of " + (n.uv_map or "default UV") if n.direction_type == "UV_MAP" else GENERATED[0]
        elif n.type == "TEX_COORD":
            if n.outputs["UV"].is_linked:
                yield n, "default UV"
            if n.outputs["Generated"].is_linked:
                yield from ((n, g) for g in GENERATED)
        elif n.type.startswith("TEX_") and n.type not in FREE and (v := n.inputs.get("Vector")) and v.enabled and not v.is_linked:
            yield n, "default UV" if n.type == "TEX_IMAGE" else GENERATED[0]


def used(mat):
    """The vertex layers a material draws with, as EEVEE counts them."""
    return {layer for _, layer in _reads(mat.node_tree)}


def _meshes(mat):
    """Every mesh that wears the material, on the mesh itself or through an object's slot."""
    found = {m for m in bpy.data.meshes if mat in m.materials[:]}
    return found | {o.data for o in bpy.data.objects if o.type == "MESH" and any(s.material == mat for s in o.material_slots)}


def _plan(mat, meshes):
    """The masks to pack as {name: nodes}, and how many layers the material would read afterwards."""
    plain, kept = {}, set()
    for n, layer in _reads(mat.node_tree):
        stored = [a for m in meshes if (a := m.attributes.get(layer))]
        if (n and n.type == "ATTRIBUTE" and stored and all(a.data_type == "FLOAT" and a.domain == "POINT" for a in stored)
                and {o.name for o in n.outputs if o.is_linked} <= {"Fac", "Factor"}):
            plain.setdefault(layer, []).append(n)
        else:
            kept.add(layer)
    after = len(kept | set(plain)) if len(plain) < 2 else len(kept | set(sorted(plain)[len(plain) // 4 * 4:] if len(plain) % 4 == 1 else ()))
    return plain, after + (0 if len(plain) < 2 else len(plain) // 4 + (len(plain) % 4 > 1))


def pack(ob, most=10):
    """Pack the masks of each material on `ob` that reads more than `most` layers. Returns {material: layers now}.
    Every mesh that shares the material gets the packed layers too. If a material would still be over the limit it raises
    before anything is changed."""
    todo = []
    for mat in {s.material for s in ob.material_slots if s.material and s.material.node_tree}:
        if len(used(mat)) > most:
            meshes = _meshes(mat)
            plain, after = _plan(mat, meshes)
            if after > MOST:
                raise RuntimeError(f"{mat.name} would still read {after} layers: EEVEE stops at {MOST} and paints it magenta")
            todo.append((mat, meshes, plain))
    done = {}
    for mat, meshes, plain in todo:
        names = sorted(plain)
        for i in range(0, len(names) - 1, 4):
            _join(mat, meshes, {n: plain[n] for n in names[i:i + 4]})
        done[mat.name] = len(used(mat))
    return done


def _join(mat, meshes, four):
    nt, k = mat.node_tree, 0
    while any(m.attributes.get(f"Masks{k}") for m in meshes):
        k += 1
    for me in meshes:
        data = np.zeros((len(me.vertices), 4), np.float32)
        for i, name in enumerate(four):
            if a := me.attributes.get(name):                # a mesh without the mask reads nought, as before
                one = np.empty(len(me.vertices), np.float32)
                a.data.foreach_get("value", one)
                data[:, i] = one
        me.attributes.new(f"Masks{k}", "FLOAT_COLOR", "POINT").data.foreach_set("color", data.ravel())
    read = nt.nodes.new("ShaderNodeAttribute")
    read.attribute_name = f"Masks{k}"
    split = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(read.outputs["Color"], split.inputs[0])
    for i, nodes in enumerate(four.values()):
        source = split.outputs[i] if i < 3 else read.outputs["Alpha"]
        for n in nodes:
            for to, muted in [(link.to_socket, link.is_muted) for o in n.outputs for link in o.links]:
                nt.links.new(source, to).is_muted = muted
            nt.nodes.remove(n)
