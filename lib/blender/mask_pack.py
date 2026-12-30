"""Pack plain point masks four to a colour layer, so EEVEE can draw a material that stacks many of them.

EEVEE gives one material about 15 vertex attributes. Past that the shader fails to compile and the whole surface
renders magenta. Cycles draws the same material correctly, so a finished film can pass while every quick preview fails.
How it was found: docs/blender/discoveries/eevee-mask-limit.md
"""
import bpy
import numpy as np


MOST = 15


def used(mat):
    """Every named layer a material reads, whatever kind of node reads it."""
    key = {"ATTRIBUTE": "attribute_name", "VERTEX_COLOR": "layer_name", "UVMAP": "uv_map"}
    return {getattr(n, key[n.type]) for n in mat.node_tree.nodes if n.type in key}


def pack(ob, most=10):
    """Pack the masks of each material on `ob` that reads more than `most` layers. Returns {material: layers now}."""
    me = ob.data
    done = {}
    for mat in {m for m in me.materials if m and m.node_tree and len(used(m)) > most}:
        nt = mat.node_tree
        plain = {}
        for n in nt.nodes:
            if n.type == "ATTRIBUTE" and n.attribute_type == "GEOMETRY":
                a = me.attributes.get(n.attribute_name)
                links = [o.name for o in n.outputs if o.is_linked]
                if a and a.data_type == "FLOAT" and a.domain == "POINT" and links and set(links) <= {"Fac", "Factor"}:
                    plain.setdefault(n.attribute_name, []).append(n)
        names = sorted(plain)
        for i in range(0, len(names) - 1, 4):
            four = names[i:i + 4]
            data = np.zeros((len(me.vertices), 4), np.float32)
            for k, name in enumerate(four):
                one = np.empty(len(me.vertices), np.float32)
                me.attributes[name].data.foreach_get("value", one)
                data[:, k] = one
            layer = me.attributes.new(f"Masks{i // 4}", "FLOAT_COLOR", "POINT")
            layer.data.foreach_set("color", data.ravel())
            read = nt.nodes.new("ShaderNodeAttribute")
            read.attribute_name = layer.name
            split = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(read.outputs["Color"], split.inputs[0])
            for k, name in enumerate(four):
                source = split.outputs[k] if k < 3 else read.outputs["Alpha"]
                for n in plain[name]:
                    for out in n.outputs:
                        for link in list(out.links):
                            nt.links.new(source, link.to_socket)
                    nt.nodes.remove(n)
        done[mat.name] = len(used(mat))
        if done[mat.name] > MOST:
            raise RuntimeError(f"{mat.name} reads {done[mat.name]} layers: Eevee stops at about {MOST} and paints it magenta")
    return done
