# Rectifying a facade from photographs

Use one local JSON file per flat wall, with your own images or frames extracted
from video. Include the same four physical corners in every view, in order
from top left to top right, bottom right and bottom left. Read pixel coordinates
from the upright photo after EXIF rotation, starting at the top left. File names
are relative to the JSON location.

```json
{
  "feature": "way/123",
  "width_m": 16,
  "height_m": 10,
  "floors": 3,
  "bays": 4,
  "views": [
    {"file":"view1.jpg","corners":[[20,20],[180,20],[200,130],[0,130]]},
    {"file":"view2.jpg","corners":[[0,0],[320,0],[320,200],[0,200]]}
  ]
}
```

Run `python -m mapgen.facade_photo wall.json output/wall --max-size 2048`.
Use a new output directory for each wall. Existing outputs are protected.

Supply the real width and height of the selected rectangle in metres. A
perspective photograph alone cannot determine its real dimensions. Optional
counts of floors and horizontal bays yield average spacing. When you include
an OSM feature ID, copy the resulting `rules.tags` entries from
`output/wall/facade.json` into your local Map Generator rules, as described
in [the building profiles](road-flow.md). Those entries affect the whole
building. The separate `facade.png` is an RGB texture for a wall with UVs
covering the full image. The generator does not automatically assign the PNG.

The tool rejects extreme perspective, undersized, mostly clipped and very
blurry views. It ranks the remaining images by usable resolution and a capped
sharpness estimate. The JSON records each rejection and the zero-based winning
index. Inspect the PNG before use. Flat walls can score poorly, noise can
inflate the score, and occlusions, shadows and lens distortion remain visible.
