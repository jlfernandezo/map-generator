# Pedestrians at crossings

Requires the graph export containing `crosswalks`. Older graphs stay static.
Generate with `--pedestrians --traffic --instancing` and use the Godot importer
and traffic controller described in [road-flow.md](road-flow.md). Regenerate
and reimport existing GLBs and their JSON companions together.

Only figures marked `crossing` within 2.6 m of a mapped curb end participate.
At a signal, pedestrians start on the green opposite the vehicle phase. A
signalised crossing with missing timing stays closed. At any crossing, pedestrians
wait for an approaching vehicle that cannot safely brake. A pedestrian already
on the road finishes crossing even when the signal changes. Incoming lanes at
the same node yield until the last pedestrian clears the road. This is
conservative on multiway junctions. The controller does not look through
multiple short links or simulate local pedestrian priority law.

Figures and their contact shadows move together between the two curbs. This
uses the existing rigid poses, without skeletal walk animation or individual
routing after arrival. Run `godot --headless --script tests/crosswalk_flow.gd`
from docs/godot to test both driving sides.
