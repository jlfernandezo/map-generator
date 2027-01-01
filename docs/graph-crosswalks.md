# Crosswalks and sign plates in the street graph

Read the optional arrays `crosswalks` and `signs` from the graph JSON. Use an
empty list if the key is missing. Coordinates are in map-local metres, X east,
Y up and Z south. The yaw is in radians, so the direction of travel is
`Vector3(cos(yaw), 0, -sin(yaw))`. Apply the map transform for world space.

## Crosswalks

Each painted crossing records the OSM road `way`, road heading `yaw`, stripe
layout `style`, paint `colour`, longitudinal `depth` and kerb-to-kerb `width`.
The `position` and two `ends` include any shift caused by parking or cycle lanes.
Ends go from left to right looking along the road heading, on either driving side.
Elevations are sampled at the road surface. Endpoints describe the full crossing
even when part of the paint lies outside the loaded area.

The `node` is a local graph index or -1 if unmatched. `signalised` records
the crossing tag. For a linked light, `signal` identifies the local junction
and `phase` is the vehicle phase. At a two-phase light the pedestrian green
matches green on the opposite phase, 1 − phase. Treat -1 as unknown and avoid
assuming a signalised crossing is free to cross. A crossing tagged
`crossing=traffic_signals` or `crossing:signals=yes` now requests signal heads
even without a separate traffic-light node. Unmarked crossings remain in
the OSM graph, without a painted crossing record.

## Sign plates

Each sign records `kind`, rendered `shape` and `text`, ground `position` of
the pole and `yaw` of the approaching driver. Shape and text use the same
country settings and overrides as the texture atlas. Elevation is sampled
from the graph terrain. These are planned placements even if furniture is
disabled. Use the edge controls for stopping decisions.
