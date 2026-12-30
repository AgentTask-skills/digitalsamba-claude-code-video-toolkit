# Magenta skin in EEVEE only

A painted character can render correctly in Cycles and solid magenta in EEVEE, with nothing wrong in the mesh or the
textures. Look in the render log for this line:

```text
EEVEE: Material Skin uses too many attributes.
```

EEVEE gives one material about 15 vertex attributes. Each Attribute, Color Attribute or UV Map node that reads a different layer uses one.
A face built from parts gets there quietly: blush, lids, lip wash, brow shade, hairline and neck each bring a mask,
and no single part is at fault. The part you added last gets the blame.

## What to do

Most of those layers hold one plain number per point. A colour layer holds four, so pack them:

```python
import mask_pack                      # lib/blender/mask_pack.py

mask_pack.pack(body)                  # after the last mask is made and wired, before saving
```

It changes only materials that read more than ten layers, and only masks stored as a float per point and read through
the node's factor output. Colours, UV maps and per-corner layers stay as they are. If a material is still over the limit
it stops with an error, so remove or bake a layer.

The packed layer is a copy. If you edit an original mask afterwards, the picture won't change. Rebuild and pack again.

## What we measured

Blender 5.3 on an Apple M4. A flat test skin adds up 24 masks and is compared with its Cycles render, on a scale of 0 to 1:

| | Layers read | Largest difference |
|---|---:|---:|
| EEVEE, as built | 24 | 0.835 |
| Cycles, packed | 6 | 0.000 |
| EEVEE, packed | 6 | 0.004 |

Run it again with `tests/python/test_blender_mask_pack.py`. We have not measured the limit on other graphics cards or older versions.

Check every painted character in both renderers before a long job. A Cycles still says nothing about the EEVEE preview.
