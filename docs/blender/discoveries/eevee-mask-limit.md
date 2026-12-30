# Magenta skin in EEVEE only

A painted character can render correctly in Cycles and solid magenta in EEVEE, with nothing wrong in the mesh or the
textures. Search the render log for `uses too many attributes`:

```text
EEVEE: Material Skin_deferred_mesh uses too many attributes.
```

EEVEE gives one material 14 vertex layers. Each different mask, colour layer or UV map it reads uses one, inside node
groups too. A normal map costs one more, even on the UV map a texture already reads. A Noise texture with nothing
plugged into Vector costs one, and the Generated output of Texture Coordinate costs two. Object attributes cost nothing.
A face built from parts gets there quietly: blush, lids, lip wash, brow shade, hairline and neck each bring a mask,
and no single part is at fault. The part you added last gets the blame.

## What to do

Most of those layers hold one plain number per point. A colour layer holds four, so pack them:

```python
import mask_pack                      # lib/blender/mask_pack.py

mask_pack.pack(body)                  # after the last mask is made and wired, before saving
```

It changes only materials that read more than ten layers, and only masks stored as a float per point and read through
the node's factor output. Colours, UV maps, per-corner layers and masks inside node groups stay as they are. Other
meshes that share the material get the packed layers too. If a material would still be over the limit it stops with an
error before changing anything, so remove or bake a layer.

The packed layer is a copy. If you edit an original mask afterwards, the picture won't change. Rebuild and pack again. A mask
written by a modifier, such as Geometry Nodes, is copied as it was before the modifier, so don't pack those.

## What we measured

Blender 5.3 on an Apple M4. A flat test skin adds up 24 masks and is compared with its Cycles render, on a scale of 0 to 1:

| | Layers read | Largest difference |
|---|---:|---:|
| EEVEE, as built | 24 | 0.835 |
| Cycles, packed | 6 | 0.000 |
| EEVEE, packed | 6 | 0.004 |

Those figures are for one plain sheet. Run the wider test with `tests/python/test_blender_mask_pack.py`. It also covers two meshes sharing a
material, and the edge: 14 layers draw and 15 don't. The test needs Blender and is skipped without it, as in CI. We have not measured the limit on other graphics cards or older versions.

Check every painted character in both renderers before a long job. A Cycles still says nothing about the EEVEE preview.
