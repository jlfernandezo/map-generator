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
automatic pedestrian detection or handoff between streamed tiles. A short link can leave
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

## Driving behavior and integration

See [before and after, test scenarios and costs](traffic-validation.md).
The following additions are optional. Existing maps keep the same entry point.

* The exporter reads directional OSM speed limits into `maxspeed_forward`
  and `maxspeed_backward` (km/h, relative to graph orientation). Each falls
  back to `maxspeed`. The controller looks one edge ahead and caps transfer
  speed even if there is insufficient braking room. Stops and short links
  can therefore still cause abrupt braking.
* Rows with `kind: "bus"` or a `bus_` model can use a busway. Through streets
  with general access remain eligible. This is scenery routing without a timetable
  or per-route restrictions. To model a boarding point, add a directed control
  such as `{"kind":"bus_stop","forward":true,"s":90,"dwell":8}` to the edge
  **before** spawning. This places the front bumper at 90 m. Keep stops upstream
  of junction controls with room to brake. The exporter does not infer boarding
  points from roadside objects.
* A game can call `lights.flow.request_lane(car, number)` between updates.
  The adjacent lane must be in the same direction and have space ahead and
  behind. Both queues protect the vehicle for three seconds. The caller decides
  where markings permit a change. No automatic overtaking is assumed.
* Add `lights.flow.occupied_crossings[node_id] = true` while pedestrians use
  the node and call `lights.flow.occupied_crossings.erase(node_id)` when the last
  one leaves. Set this before the simulation step. Already committed traffic
  clears first. A mapped crossing alone does not imply pedestrian presence.
* The model assumes 1.1 m/s² bus and 2 m/s² car acceleration, 3 m/s² typical
  braking, 1.6/1.2 s following times above creep speed and a 3 s priority
  window for moving leaders without controls. These are simulation choices.
  With #20 keep the shared pose calculation. With #21 supply occupancy separately
  per loaded graph and keep its shared light clock. Neither patch is required.

### Mapped turns and ground contact

`road_visits.gd` plans optional curb turns from the directed car graph during
spawn. It does not infer connections from nearby POIs. Turning demand is a
deterministic heuristic, not a journey planner or a complete turn restriction
model. Service roads need an onward exit. Parking occupancy uses static
`furniture.parked_cars` data. The generator removes synthetic stalls that
obstruct selected carriageways before export.

The optional `traffic_ground` grid stores row-major centimetre elevations
with map-space origin and positive spacing. It is omitted above 262144 cells.
The runtime samples the terrain triangles at axle and lateral offsets.
Keep the grid and road graph in the same local frame. See the
[scene comparison and limitations](traffic-scenes.md).

For two one-way approaches joining a sufficiently wide one-way exit,
the reservation distance uses the approach angle and the exit width.
A vehicle approaching a stop line checks for a protruding rear even
across a short split. On acute ramp forks without controls the recycle
point can move forward, capped at the original spawn position. Reentry
checks clearance in both directions. See the [current replay](traffic-merge.md).
