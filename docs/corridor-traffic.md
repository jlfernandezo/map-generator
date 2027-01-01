# Streaming traffic in Godot

Generate a corridor from any GeoJSON route. Use a fresh output directory and
keep the graph enabled. For example, these two repository routes exercise
the same workflow as an international project.

```sh
mapgen corridor --path docs/ejemplos/metro_l4.geojson --traffic --instancing -o output/l4
mapgen corridor --path docs/ejemplos/metro_valparaiso.geojson --traffic --instancing -o output/coast
```

Keep the files named by each row of `corredor.json` together with the manifest.
Enable the Mapgen importer before importing GLBs. Include JSON files in the
game export. Attach `mapgen_streamer.gd` to a Node3D, assign the manifest and
a target and enable **Corridor Traffic** before loading the route. Leave it
disabled for games that already provide their own traffic system.

A full piece with metadata receives a child called `MapgenTraffic` before the
streamer emits `tile_loaded`. Its simulation follows the piece offset. Without
a graph the helper runs the lights alone. Existing controllers are preserved.
The helper is released with its piece when unloaded or replaced by a distant
LOD. Regular tile maps and the backdrop are unaffected.

Signal timers continue from the streamer's simulation time when pieces reload.
Junction IDs remain local to each piece. This does not merge junctions at
boundaries or transfer vehicles between pieces. Cars start from the exported
placements on reload. JSON parsing and instance binding currently occur on
the main thread when each full piece enters the scene.

Run `godot --headless --script tests/corridor_traffic.gd` from `docs/godot`
to test the manifest lifecycle without external data.
