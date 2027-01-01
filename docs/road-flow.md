# Shared city runtime for Godot 4

Generate a single map with `--traffic --instancing` and keep the graph enabled.
Enable the Mapgen importer before importing the GLB. Keep the adjacent JSON and
graph JSON in the game export. The editor dock wires the traffic node when adding
a map. For a map loaded from code, attach `addons/mapgen/mapgen_traffic.gd` to
a child Node and set `metadata_path` to the map JSON before entering the tree.
Keep a single clock per map. Without metadata, the helper only changes lights.
Baked meshes remain static. Games which provide their own fleet can instantiate
`road_flow.gd` with a MapgenData instance and a Callable returning Green, Amber
or Red for (junction, phase). Call spawn for each furniture.traffic record,
advance once per frame, then use pose in map space (+X forward).

## Data contract

Optional edge.controls entries describe each painted stop line. The kind is
stop, give_way or traffic_signals. The boolean forward selects the approach.
The distance s in metres always starts at edge.from, including reverse travel.
Signal entries also carry signal and phase, matching the GLB signal heads.
Traffic rows have a length in metres. The graph and lane numbers remain compatible
with the static export. Per-edge driving_side overrides the map default.

The runtime uses longitudinal queues, braking distance, a stop dwell, a
conservative reservation per node and a check for space at the exit. The
straightest available continuation is preferred. A cubic joins the actual
offset lanes, with a bend speed estimated from angle and available length.
Reservations last until the rear clears the junction plus the queue gap.
A link shorter than one vehicle plus that gap also checks one downstream
junction and its exit lane before entry. A dead end recycles a car at
the start of its original lane when clear. It does not yet implement independent turn phases,
legal priority tables for each country,
pedestrian detection or handoff between streamed tiles. A short link can leave
a vehicle too little braking distance. These guards do not
model swept body envelopes or resolve multi-node gridlock. The controller is for scenery.

## Reference measurements

In local rules.tags, override an ordinary building from survey observations.
Use the type and identifier from the source dataset. Do not upload the
mapgen-specific keys to OSM.

```json
{"tags":{"way/123":{"mapgen:facade":"balconies","mapgen:bay_width":"2.7",
"mapgen:floor_height":"3.2","mapgen:balconies":"continuous"}}}
```

Profiles are classic, balconies, wide, shutters, loggias, glass, ribbon, grid
and panels. Balconies accepts individual, continuous or none on the balconies
profile. Bay spacing accepts 0.8–12 m and floor spacing 2–8 m. Overall building
height and wall length still constrain the final integer counts. Invalid values
fall back to generation. Residential awnings and fabric are baked into the
shared balcony atlas with relief and roughness. No game textures are required.

## Offline checks

Run `python -m pytest` at the repository root. From docs/godot run
`godot --headless --script tests/road_flow.gd`. Also run
`godot --headless --script tests/road_turns.gd` for mirrored turns and a
blocked three-metre link. Check the log for script errors
as well as the exit status.
