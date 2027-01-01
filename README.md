# mapgen

*English · [Español](README.es.md)*

Pick a point on the map and a radius, and mapgen builds a 3D model of that place, ready for Godot:
terrain with real elevation, buildings, streets, water and trees, in a single `.glb` file. It works
anywhere in the world: all the data it uses is open and has global coverage.

![Plaza de Armas in Santiago, Chile, generated with mapgen and rendered in Godot 4.5](docs/preview.jpg)

*Plaza de Armas, Santiago: 600 × 600 m generated with one command, as it looks in Godot 4.5.*

## Getting started

mapgen is a program that runs on your own computer. It downloads the data for the place you choose
(OpenStreetMap, elevation, satellite imagery) and writes the model to a folder of yours. No accounts,
no uploads.

**1. Install it.** Pick one of these:

- **No Python needed:** download `mapgen-windows-x64.zip` or `mapgen-linux-x64.tar.gz` from the
  [releases page](https://github.com/jlfernandezo/map-generator/releases), unpack it and use the
  `mapgen` program inside (`mapgen.exe` on Windows).
- **With Python 3.10 or later:** run `pip install .` in this project's folder (details under
  [Installation](#installation)).

**2. Generate a place.** Again, two ways:

- **With a map, in your browser.** Open a terminal and run:

  ```bash
  mapgen serve
  ```

  Your browser opens with a world map. Zoom in to the place and click it (or type its latitude and
  longitude in the side panel), set the radius and press **Generar modelo** (*Generate model*). You will
  see the progress and, when it finishes, the 3D model in the **Vista 3D** (*3D view*) tab, with a button
  to download the `.glb`. The files are also saved in an `output/` folder next to where you ran the
  command.

  The page is served by mapgen from your own computer: the address the terminal shows
  (`http://localhost:8765`) only works on that computer and nothing is published on the internet. If
  your browser does not open by itself, paste that address into it. Keep the terminal open while you use
  the map, and close it (or press Ctrl+C) when you are done.

- **With a command**, if you already know the coordinates (latitude and longitude, as you would copy them
  from any map):

  ```bash
  mapgen generate -33.4372 -70.6506 --radius 300 -o output/santiago.glb
  ```

  Progress is printed in the terminal and the model ends up in `output/santiago.glb`.

**3. Open it in Godot 4.** Copy the `.glb` and the `.glb.import` next to it into your project and drag the
`.glb` into a scene. The point you picked sits at the origin and 1 unit is 1 meter. See
[In Godot 4](#in-godot-4); if you would rather generate maps without leaving the editor, there is a
[Godot plugin](#godot-plugin).

If something does not work, `mapgen doctor` checks the installation and the connection to each data source.

The program's interface and messages are in Spanish; this README explains every option in English.

## What it generates

| Layer | Source | Result |
|---|---|---|
| Terrain | Open elevation data (Mapzen Terrain Tiles) | Mesh with relief, split into tiles |
| Ground | OpenStreetMap + satellite imagery as a reference | Catalog textures (grass, dirt, sand, rock, paving…) chosen by the surface at each point; no trees, cars or shadows baked in |
| Satellite imagery | Esri World Imagery | Not part of the model: only read to find out what the ground is and what color the roofs are |
| Buildings | OpenStreetMap + street-level photos | Footprints extruded to their height; catalog roof (tiles, corrugated metal, slate, shingles, concrete slab, thatch, glass or flat) in the color seen from above; facades with windows and, where photos exist, their real color |
| Optional LoD2 | [Local CityJSON or CityGML](docs/citymodel/README.md) | Import closed roof and wall geometry where a building matches unambiguously. Other buildings keep the usual generator. |
| Landmark buildings | OpenStreetMap + Wikidata + Wikimedia Commons | Churches, hospitals, universities, shopping malls, terminals and others get a facade of their own type, height and color taken from their record and reference photo, and shaped roofs |
| Airports and ports | OpenStreetMap and satellite imagery | Runways and taxiways with markings; piers raised above the water; ships, containers and gantry cranes |
| Streets | OpenStreetMap + [rules](docs/reglas.md) | Roadway, sidewalks with curbs and curb ramps, marked lanes, turn arrows, stop lines, pedestrian crossings in the country's style, cycle lanes, bus lanes, parking and medians |
| Railways | OpenStreetMap + rules | Ballast, sleepers and two rails per track at the right gauge; trams flush with the road; platforms with a safety strip; bridges and viaducts |
| Street furniture | OpenStreetMap + rules | Street lamps, traffic lights, benches, bus stops, bollards and signs (STOP, give way, speed limit) |
| Water and sea | OpenStreetMap | Flat meshes; the sea is flattened to level 0 |
| Missing buildings | Microsoft Global ML Building Footprints | Where OSM has no building, its footprint detected in aerial imagery is used |
| Bridges and tunnels | OpenStreetMap + elevation | Raised decks with ramps, railings and piers; multi-level flyovers; tunnel portals with a ramp or stairs |
| Fences, walls and hedges | OpenStreetMap (`barrier=*`) | Follow the terrain at their tagged height; leave street crossings open |
| Trees | OpenStreetMap + satellite imagery as a reference | Broadleaf, conifers and palms according to the tagged species; forests and parks filled in |

![Street level: traffic, parked cars, pedestrians, sidewalks with paving and shopfronts](docs/calles.jpg)

Next to the `.glb` mapgen writes a `.json` with the geographic origin, the centerline of every street
(with its lanes, direction and sidewalks, for `Path3D`, navigation or traffic), the position of every tree
and every piece of street furniture (for example, to put a light on every lamp), the street-level photos
used as references and the list of landmark buildings with their name, type, position and links to their
photos. It also holds the [game data](#game-data-street-graph-places-and-addresses): named places,
addresses and street names and, in a separate `_grafo.json` file, the street graph so cars and
pedestrians can find their way.

## Installation

### With Python

Requires Python 3.10 or later. It is best to install it inside a virtual environment; from the project
folder:

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate      # on Windows: .venv\Scripts\activate
```

```bash
pip install .
```

That installs the `mapgen` command and its libraries (numpy, pillow, requests, shapely and mapbox-earcut).
Every time you open a new terminal, activate the environment (the second command) before using `mapgen`.

To hand it to other people you can build a single installable file (`.whl`) that holds everything the
tool needs, web interface included:

```bash
pip wheel --no-deps -w dist .
```

```bash
pip install dist/mapgen-*.whl     # on the other computer
```

The web interface does not depend on any CDN: Leaflet and three.js ship inside the package
(`mapgen/web/vendor/`). The network is only needed for the map data.

### Windows and Linux executables (no Python install)

Every release comes with two ready-to-use packages:

- `mapgen-windows-x64.zip` with `mapgen.exe`
- `mapgen-linux-x64.tar.gz` with `mapgen`

It is a single file that already contains Python, the libraries and the web interface. You use it like
the installed command, from a terminal opened in the folder where you unpacked it: `mapgen serve`,
`mapgen generate …`, `mapgen doctor` (on Windows `.\mapgen.exe serve`, on Linux `./mapgen serve`).
The package also includes the `addons/` folder with the Godot plugin and the same executable in
`addons/mapgen/bin/`: copy it into your project and the Godot panel generates maps without Python on
the computer.

They are built by the [`.github/workflows/ejecutables.yml`](.github/workflows/ejecutables.yml) workflow
on real Windows and Linux machines (it runs the tests, builds the executable and tests it). They are
published when a `vX.Y.Z` tag is created; between releases they are kept as artifacts of each run in the
*Actions* tab. To build your own, on the target system:

```bash
pip install . pyinstaller
```

```bash
python packaging/build.py
```

### Checking the installation

```bash
mapgen --version
```

```bash
mapgen doctor
```

`mapgen doctor` checks the Python version, that the libraries are present, that the cache folder is
writable and that each data server responds (the Overpass mirrors, elevation, satellite imagery,
street-level photos and Wikidata). It prints one line per check, with `OK` or `FALLA` (*fail*) and the
reason:

```
  [OK   ] Python: 3.12.3
  [OK   ] Biblioteca numpy: 2.1.0
  [OK   ] Carpeta de caché (.mapgen-cache): se puede escribir
  [falla] OpenStreetMap (Overpass): overpass-api.de: el servidor no respondió a tiempo (no impide generar)
  [OK   ] Datos de OpenStreetMap: 3 de 4 espejos responden; se usarán los que responden
  [OK   ] Elevación: s3.amazonaws.com: responde
```

It exits with a non-zero code only if something required for generating fails: Python, a library, the
cache or all the OpenStreetMap mirrors at once. The other servers are optional (without elevation the
terrain is flat, without photos the facades have no real color) and are marked `falla` in lowercase.
`--no-network` skips the network checks and `--cache-dir` checks a different folder.

## Usage

### With a map (web interface)

```bash
mapgen serve
```

Starts the interface on your computer and opens your browser on it (see
[Getting started](#getting-started)).

1. **Mapa** (*Map*): zoom in to the place and click it, or type its latitude and longitude; the square
   shows the area that will be generated.
2. Set the radius and the options (cars, pedestrians, night, ground…).
3. **Generar modelo** (*Generate model*): the bar shows the progress. A new place takes a few minutes;
   downloads stay in the cache, so repeating it is much faster.
4. **Vista 3D** (*3D view*): look around the result and download the `.glb`. The files are also saved in
   `output/`.

`mapgen serve` options: `--port` changes the port (8765 by default), `--no-browser` does not open the
browser, `--output-dir` picks the output folder and `--cache-dir` the download folder. The interface is
only reachable from your own computer; `--host 0.0.0.0` opens it to the other computers on your network,
with no password, so only use it on a network you trust.

### From the command line

```bash
mapgen generate LATITUDE LONGITUDE --radius METERS -o FOLDER/NAME.glb
```

For example, 300 m around the Plaza de Armas in Santiago, with parked cars, traffic and pedestrians:

```bash
mapgen generate -33.4372 -70.6506 --radius 300 --parked-cars --traffic --pedestrians -o output/santiago.glb
```

Coordinates are decimal degrees, latitude first (as you copy them from any map: south of the equator
and west of Greenwich they are negative). The map is a square `2 × radius` on each side, centered on the
point. Most used options:

[Visual profiles, comparisons and water in Godot](docs/visual.md)

| Option | What it does | Default |
|---|---|---|
| `--visual` | Vehicle, water, harbour and street furniture detail (`low`, `medium`, `high`, `ultra`) | Medium in the web app and Godot. The CLI keeps configured rules when omitted |
| `--radius` | Radius in meters (20 to 5000) | 300 |
| `--resolution` | Meters per pixel of the ground texture | 0.3 |
| `--no-facade-details` | Flat facades: no relief, no distinct ground floor, cornices or balconies (lighter files) | with detail |
| `--no-urban-details` | No shop name signs or awnings | with them |
| `--parked-cars` | Parked cars where OpenStreetMap says parking is allowed (street strips and parking lots) | no cars |
| `--traffic` | Cars, buses, trucks and vans driving along the street lanes | empty streets |
| `--pedestrians` | Pedestrians on sidewalks, crossings, bus stops, plazas and platforms, more where there are shops and stations | no pedestrians |
| `--no-power-lines` | No poles, pylons or cables for power lines | with them |
| `--ground` | `tiled`: repeating materials, sharp up close. `catalog`: one painted image per tile. `satellite`: the satellite photo laid on top | `tiled` |
| `--textures` | Folder with your own textures (`grass.jpg`, `grass_normal.jpg`, `grass_orm.jpg`…) | — |
| `--texture-size` | Side length in pixels of each material texture | 1024 |
| `--no-download-textures` | Don't download textures: use only yours and the ones bundled with the tool | no |
| `--terrain-step` | Terrain cell size, in meters | 4 |
| `--chunk-size` | Side length of each terrain tile, in meters | 512 |
| `--flat` | Flat terrain | no |
| `--flatten-window`, `--flatten-slope` | Which rises and dips are considered false and get flattened | 200 m and 5° |
| `--no-buildings`, `--no-roads`, `--no-water`, `--no-trees`, `--no-furniture`, `--no-barriers` | Remove a layer | — |
| `--no-front-yards` | No front yards, house fences or party walls | with front yards |
| `--no-rails` | No tracks, platforms or railway viaducts; their strip is still left clear (to place your own, e.g. those of a train simulator) | with railways |
| `--no-level-water` | Don't level the water (flat lakes and sea, rivers that only flow downhill) | leveled |
| `--climate` | Climate used to choose vegetation and house roofs (`auto`, `temperate`, `arid_hot`…) | `auto` |
| `--fecha` | Date (`AAAA-MM-DD`) for the foliage season: deciduous trees bare in winter and yellow in autumn, depending on the hemisphere | the month from `--mes`; with neither, all trees in leaf |
| `--mes`, `--sin-nubes`, `--sin-bruma` | Month of the year (1–12) for clouds, haze and sun; remove the clouds or the haze from the sky the map passes to Godot and the viewer | yearly average, with both |
| `--no-roof-details` | No parapets, rooftop equipment, shop windows or beacons | with details |
| `--night-lights` | Street lamp lights inside the model, plus glowing street lamps, windows, shop windows and landmark buildings | no |
| `--light-temperature` | Street lamp color, in Kelvin (2000 sodium … 5500 cold) | 3000 |
| `--rules` | JSON file with your street rules | bundled rules |
| `--models` | Folder with your own `.glb` models | bundled models |
| `--no-photos` | Don't use street photos for facade color | — |
| `--no-ml-buildings` | Don't fill in buildings missing from OSM with the footprint catalog | — |
| `--no-landmarks` | Don't treat landmark buildings differently or query Wikidata | — |
| `--save-references` | Save the reference photo of each landmark building in `<nombre>_referencias/` | — |
| `--mapillary-token` | Add Mapillary photos | Panoramax only |
| `--instancing` | Trees and furniture as copies of one model (`EXT_mesh_gpu_instancing`); in Godot this requires the plugin. Shrinks the file a lot where there is forest | merged meshes |
| `--copy-triangles` | Triangle cap for the merged copies of trees and furniture; above it their models are simplified (0 = never) | 500000 |
| `--no-compact` | Save meshes uncompacted, everything in 32 bits | compact |
| `--tiles METROS` | Map in parts: a folder with one `.glb` per tile of that side length, shared textures and `tiles.json` | a single `.glb` |
| `--no-tiles-lod` | With `--tiles`, don't write the lightweight version of each tile | written |
| `--no-collision` | Don't generate collisions in Godot | — |
| `--no-graph` | Don't write the street graph (`<nombre>_grafo.json`) | — |
| `--no-places` | Don't include named places, addresses or street names in the `.json` | — |
| `--offline` | Don't use the network: only what is already in the cache | — |
| `--imagery-url` | Another imagery provider, as a `{z}/{x}/{y}` template | Esri |

`mapgen generate --help` shows them all. Downloads are saved in `.mapgen-cache/`, so generating the same
place again is almost instant.

To generate only a strip along a line (the route of a metro or train line) instead of a
square, see [Corridor mode](#corridor-mode-just-a-strip-along-a-line). To
enlarge a map in parts later, see [Enlarging a map](#extending-a-map-toward-the-cardinal-directions).

## Street rules

Each OpenStreetMap way becomes a roadway, sidewalks, markings and street furniture according to rules per
road type. OSM tags take priority when present (`lanes`, `width`, `sidewalk`, `oneway`); the
rules are what gets assumed when they are missing. To change them:

```bash
mapgen rules > mis-reglas.json
```

```bash
mapgen generate -33.4485 -70.5720 --rules mis-reglas.json
```

The file only needs what you want to change. Each rule is described in detail in [docs/reglas.md](docs/reglas.md).

### Roadway details

![Midtown in New York (yellow center line, two-line crossings, bus lane) and Whitehall in London (left-hand traffic, red bus lane, median)](docs/detalles_calle.jpg)

Everything comes from OpenStreetMap tags, in the style of the country where the point falls. What OSM doesn't
say is not invented: without `turn:lanes` there are no arrows, without `maxspeed` there is no speed sign.

| Detail | OSM tags | What gets drawn |
|---|---|---|
| Turn arrows | `turn:lanes`, `turn:lanes:forward` / `:backward` | One arrow per lane before the stop line; on long stretches it is repeated 30 m earlier |
| Stop lines | `highway=traffic_signals`, `stop`, `give_way` nodes and crossings with `crossing=traffic_signals` | Solid line (dashed for yield) across the approaching half, before the crosswalk |
| Crosswalks | `highway=crossing` nodes, `crossing:markings` | Zebra, two lines, ladder or dashed lines, depending on the tag or the country; curb ramp on each side |
| Bike lanes | `cycleway`, `cycleway:left` / `:right` / `:both` = `lane` or `track`; `highway=cycleway` | Colored strip (red, green or blue depending on the country) with a line and bicycle symbols; `track` sits at sidewalk height |
| Bus lanes | `busway*=lane`, `lanes:bus`, `lanes:psv`, `bus:lanes`, `psv:lanes` | Thick solid line, BUS lettering and, in some countries, colored pavement |
| Parking | `parking:left` / `:right` / `:both` = `lane` or `street_side` (and the old `parking:lane:*` scheme) | Strip that widens the roadway, with parallel, angled or perpendicular bays |
| Central median | two one-way carriageways running in parallel | Curbed island between them: grassed if wide, concrete if narrow |
| Signs | `highway=stop` and `give_way` nodes; `traffic_sign=*` (and `:forward`/`:backward`); `maxspeed` and `oneway` on the way; `highway=bus_stop` with `shelter=no` | Pole with a sign on the driving side, facing approaching traffic; PARE, ALTO or STOP depending on the country; one-way and bus stop pole |

**Road signage** (`mapgen/signage.py`, `signs` rule). OSM data comes first: `traffic_sign=*` nodes
(a separate, optional query) are read by their human-readable value (`stop`, `give_way`, `maxspeed`…)
or by the country-prefixed code from the most common catalogs (`DE:206`, `US:R1-1`, `ES:R-301[50]`…); on
the roadway the sign goes on the approaching side according to `direction` (`forward`/`backward` or degrees of
traffic heading) and, off the roadway, where OSM drew it. A `highway=stop`/`give_way` drawn right at the
intersection goes only on the lowest-ranked approach (unless `stop=all`). Then, plausible rules: at an intersection
with no traffic light or OSM sign within 30 m, a local street meeting a `tertiary` or higher gets a STOP sign with
its stop line (`signs.implied`: `stop`, `give_way` or `none`); each block of a `oneway` road starts with a
double-sided one-way sign (white arrow on blue, Vienna-style; `ONE WAY` in black, North American
style); and a bus stop without a shelter (`shelter=no`) gets its pole with the bus sign. The North American
YIELD sign says `YIELD`. All sign faces share one atlas and the poles are copies of a single mesh
(`SignPoles` node). Street name signs at corners still come from `extras.name_posts`.

Painted bike lanes and parking are added to the width given by the lanes. If there is a facade
over the side in question, that side stays as it was. Per-country styles are in `country_styles`
and can be changed or extended ([docs/reglas.md](docs/reglas.md#estilos-por-país-country_styles)).

### Railways

![Tokyo Station: tracks on a viaduct with sleepers and rails, platforms with a yellow edge strip](docs/ferrocarril.jpg)

Each track (`railway=rail`, `light_rail`, `subway`, `narrow_gauge`, `tram`) gets two rails at the gauge
from its `gauge` tag (1.435 mm if missing). Trains run on ballast with sleepers; at a level crossing
the ballast drops and the rails sit flush with the pavement. Trams run flush: on the roadway
only the rails are visible, and off it they run on a slab, or on grass or ballast if OSM says so. A line with `tracks=2` splits into two tracks.

A track with `bridge=*` (or with `layer` above zero) that passes over a street, a path or another track rises
5,5 m per level, just like street bridges, with deck, railings and piers. Since a train can't climb
7 % ramps, that height comes down along the neighboring track at 3 %: the embankment. Where there is room on the sides it is
earth, with grass slopes (1,5 horizontal to 1 vertical, `Embankments` node); next to buildings, streets, water
or another viaduct it sits between retaining walls.
The deck of a railway bridge follows the terrain, but doesn't dip into hollows more than the
track gradient allows (`rails.max_grade`); that profile is computed over the whole OSM track with the elevation
read at its own points, not from the map relief. That way a viaduct several kilometers long, cut into
segments of a corridor, has the same height on both sides of each cut, and its walls and railings run
continuously (previously each segment drew a straight line between the ends of the track based on its own relief edge, and the
viaduct had 2 to 5 m steps between segments). Between two parallel tracks on a viaduct the railing is removed
only where the neighbor really has a deck at the same height: where it comes down to the ground, the wall continues.
Platforms (`railway=platform`, `public_transport=platform`) are raised 0,9 m above the nearest
rail (0,3 m next to a tram) and have a yellow strip along the edges that face a track.

Sleepers are pieces with relief as long as there are no more than 3.000 (`rails.max_sleeper_meshes`); in a
large station they become a cutout texture, costing two triangles per track segment. At
Tokyo Station (10,5 km of track in 500 × 500 m) the whole railway adds up to about 60.000 triangles; with one piece per sleeper it would be 162.000.

**Trackside strip** (`mapgen/trackside.py`, `trackside` rule): the ballast changes tone in stretches and its slopes are
earthier; under each rail there is a rust strip and oil stains in the middle (more on diesel railways than
on the metro). Where the track is at grade (not on a viaduct, walled embankment, tunnel or level crossing), dirt
and weeds grow along the edges of the ballast and between neighboring tracks, with scattered clumps: little on a metro
(`railway=subway`), more on a railway and a lot on freight tracks, sidings and yards (`usage=freight`, `service=*`);
`trackside.weeds` sets how much per type. Along one side of each group of tracks runs a concrete cable trough
with the occasional signal cabinet (`cabinet_every`), and in the city a perimeter fence between the track and what
surrounds it: wire mesh, or a concrete wall on a railway next to a street. It isn't fenced where OSM already has a
`barrier` within 4 m, in front of roadways, buildings or platforms, or where the terrain jumps (cutting or embankment).
Stains, weeds and mesh share a single texture (`TracksideAtlas`); the clumps are copies of the wild grass and the
cabinets copies of a single model (`Trackside`, `TrackWeeds`, `CableTroughs`, `TrackFencePosts`, `TrackWalls`,
`SignalCabinets` nodes). With `"trackside": {"enabled": false}` everything goes back to how it was before.

### Cuttings, catenaries, crossings, airports and quays

![Embankment; catenary; level crossing with crossbuck and barrier; tram on grass; traffic lights with pedestrian head; parking lot by aisles; metro entrance in a facade; runway threshold with its number; brick and steel quays](docs/medidas.jpg)

More things that OpenStreetMap already records and are now drawn, with rules that apply in any country
(details in [docs/reglas.md](docs/reglas.md#trincheras-y-terraplenes-earthworks)):

- **Cuttings and embankments.** A track or street with `cutting=*` drops into a trench with earth
  slopes; with `embankment=*` it rises on an embankment. The terrain is modified before everything else, so
  roadway, ballast and trees end up where they should. At the ends the difference returns to zero at the
  track's gradient.
- **Catenaries** over electrified tracks (`electrified`, `voltage`): poles with cantilever arms, zigzag contact
  wire and, on trains, a messenger wire with droppers. `RailGear` node.
- **Third rail** (`electrified=rail`, and one more in the middle with `4th_rail`): conductor rail beside the
  track, on insulators and with its yellow cover.
- **Viaducts:** steel handrails with posts on the concrete parapet of each railway bridge (not
  on the side where another deck is still attached).
- **Platform canopies:** a platform with `covered`, `shelter` or `roof` that isn't under a building (the station
  hall is usually drawn as `building=roof` or `train_station`) gets a flat roof on posts along
  its long axis, at 3,6 m. `PlatformRoofs` node.
- **Switches, buffer stops, signals and level crossings** from OSM nodes: point motor, buffer stop with plate,
  signal (or dwarf signal) on its side, and level crossing with crossbuck, lights and barrier according to
  `crossing:*`.
- **Trams on their own strip:** on grass (`surface=grass`) or ballast when OSM says so; otherwise, flush.
- **Center turn lane, per-lane widths and reversible lanes** (`lanes:both_ways`, `width:lanes`).
- **More signs:** no entry, roundabout, no parking and no stopping, pedestrian crossing, and maximum height
  at tunnel entrances.
- **Tunnel portals** with a concrete frame, lights on the walls and a maximum height sign (`maxheight`).
- **Metro entrances inside a building:** a dark opening with a frame and a blue sign on the facade.
- **Traffic lights with pedestrian heads and turn arrows** when the intersection calls for them.
- **Parking lots by their aisles** (`service=parking_aisle`): cars parked side by side on both sides. Each
  car collides as two boxes (body and cabin).
- **Signs sized to the frontage,** and a pictogram of the business type for unnamed shops.
- **Airports with ICAO markings:** runway with threshold bars, its number at each end (from `ref`,
  or from the heading if missing) and aiming point, taxiway with a yellow
  line, holding points (`holding_position`), parking stands (`parking_position`) and the
  apron edge.
- **Quays according to OSM:** a `man_made=quay` makes a quay even with grass behind it, and the wall is of the
  recorded material (brick, stone, concrete, wood or steel).

## Facades, trees, roofs and pavement in more detail

![The same street and the same plaza, before and now](docs/realismo.jpg)

**Facades.** Each facade texture is painted together with its relief: a window is a recess with a frame,
sill and lintel, with its shadow, its normal map and its roughness (glass shines, the wall doesn't).
In addition:

- **Variants.** Residential: vertical windows with moldings, French windows, or wide windows with
  air conditioning units. Offices: curtain wall (towers), glass bands, or a concrete grid. A tower
  over 40 m is offices unless OSM says it is residential (`apartments`, `residential`,
  `dormitory`): that one gets windows and balconies, unless its material is glass. Depending on
  `building:material` (or `building:facade:material`), any building can be **exposed concrete**
  (formwork marks and ribbon windows), **metal panels** (ribs and wide
  windows) or **wood** (vertical boards); for residential only wood and brick count (a
  "concrete" block gets stucco). A landmark building with no recorded material whose reference photo
  shows a lot of bluish glass under the sky is drawn as a curtain wall. Each
  building picks one based on its OSM identifier, so two generations give the same result.
- **More facade types** (`mapgen/facade_types.py`). Besides the ones above, on the same sheets
  of 4 × 4 modules: **social housing block** (plain wall, small repeated windows, small bathroom window,
  stairwell and exposed slab), **roller shutters** with their box, **loggias** (recessed balcony with a
  solid parapet), **panel cladding** with long aluminum windows (low, recent offices and
  shops), **exposed brick** (soldier-course brick lintel, or wide windows with a projecting course) and
  **exposed concrete** (board formwork with deep openings, or panel formwork with tie holes and
  ribbon windows). The choice depends on `building`, the height or `building:levels`, and `start_date` (the
  postwar block between 1940 and 1995, brick more in older buildings, concrete in public, educational
  or healthcare buildings from 1950 to 1990), seeded by `osm_id` where the data falls short; `building:material`,
  `building:color` and the color from street photos override all of that. Low houses sometimes get a
  ground floor with a barred door, a shutter and a metal roll-up garage door. Balconies can be **projecting**
  (one per French window) or **continuous** (one slab per floor along the whole wall, more common in buildings of
  four floors or more and modern ones; also as a gallery in some blocks). Each variant is one more material
  only if it appears in the scene, and the new ones use a single lit-window pattern; each
  building's color is still the usual per-vertex tint.
- **Glass panes that differ from one another.** Each window has its own tone: the top reflects the sky and the silhouette of
  the buildings across the street (lighter), the bottom shows a dark room painted in perspective (ceiling,
  walls, sometimes a lamp and furniture in shadow), so there is depth without a custom shader. In
  residential buildings, some have curtains, sheers, blinds or roller shutters half lowered, in fabrics of various
  colors, and the frames vary (the one from the sheet and some renovated windows in aluminum, wood or
  painted). In offices the curtain wall panes reflect one continuous environment, consistent from pane to
  pane. In the ORM the glass is smooth and somewhat metallic (it reflects) and the wall rough. At night light only comes out
  through what each pane lets through: the ceiling and the lamp glow, furniture blocks it, a curtain looks
  soft and a blind almost nothing; each lit window has its own intensity and tone, and in houses
  some stay in the blue glow of the TV.
- **Distinct ground floor.** In residential buildings, a door and windows (with or without bars, see below); in offices, a
  glazed entrance. Where OSM says there are shops, the shop windows are still there.
- **Real moldings.** A cornice under the flat roof of classical-style buildings and a band
  above the ground floor.
- **Balconies** with slab and railing on buildings with French windows, except against the neighboring building.

**Shops and party walls.** Shop windows have their own sheet: a plain board for the sign (the
real name is shown by the shop sign, see [Urban detail](#urban-detail-signs-awnings-cars-and-cables)),
a lintel with shadow, glass with merchandise and a door, a stone or tile base, a metal shutter
half lowered, and a shopfront with wooden frames. At night the glass lights up. Shop windows go only on
walls facing a street, a path or a plaza: the back of the shop, facing a courtyard or the lot behind,
gets a service door and barred windows, and no sign goes there either. Walls attached to a
neighboring building have no windows: whatever rises above a lower neighbor is a blank wall of patched
stucco or brick, with the texture repeated every 4 m instead of stretched. Loose roofs (porches, sheds),
upper building parts and overlapping outlines don't count as neighbors, because
that is usually badly drawn data.

**Believable ground floor** (`mapgen/groundfloor.py`, `ground_floor` rules). Shop windows go on buildings
with a shop in OSM (`shop`, food, bank, or one of those as a point inside) and also those with an office
or a service open to the street (real estate agent, notary, post office, currency exchange, dentist;
any `office` with `level=0`); a point with `level` of 1 or more is upstairs and doesn't count. A
mixed-use building (`building:use=mixed`, `residential;retail`…) facing an avenue or major street
(`trunk` to `tertiary`), and some apartment buildings of three floors or more on
`landuse=commercial`/`retail` land facing one of them, also have shops downstairs (the fractions,
deterministic by `osm_id`, are `mixed_use_share` and `commercial_zone_share`). Which wall faces what is decided
by looking straight out from each wall: at the avenue, at another street or plaza, or to the back (inner courtyard, back of the
lot, party wall); whatever faces a courtyard never gets a shop window, sign or awning. Some of the shopfronts
(`closed_shutters`, 25 %) use the sister sheet with two metal shutters lowered to the ground, which
don't light up at night; shops without a sign sometimes get colored awnings over one or two shop windows
on the street-facing walls (`awnings`). In residential buildings, window and door bars depend on the country
(`country_styles.<país>.window_bars`, the fraction of houses with bars: high in much of Latin America
and South Africa, low in northern Europe, North America and Japan; a country with no data uses 0,35). The
garage door is no longer painted on the sheet: it is a separate piece (a single shared sheet of four
doors: sectional, roll-up, wood and sheet metal) where a `service=driveway` reaches the
house, centered on a ground-floor module; on a `building=garages` there is one per bay, and where the neighborhood
has no driveways drawn, a fraction of the houses (`garage_share`) have one on their longest street-facing
wall. Everything uses shared sheets: there are no per-building textures.

**Loose roofs.** A `building=roof` or `building=carport` (a covered platform, a carport, a gas station)
has no walls: if OSM doesn't give its `min_height`, it is drawn as a 40 cm slab above the highest ground
it covers, not as a box down to the floor. If it covers a track and OSM doesn't give its height either, the slab sits at
at least 6 m, so the train can pass.

**Buildings over the track.** Any building whose footprint covers an at-grade or cutting track (a
terminal or a station built on top) doesn't raise walls over it: the strip 3 m on each side of the
centerline is left clear and, if the building is tall, that part is raised 6 m off the ground, like a bridge
with the train passing underneath. A station building (`building=train_station`,
`public_transport=station`) that covers the track is raised entirely, like the mezzanine spanning the cutting:
its footprint usually also covers the platforms between the tracks. A viaduct station has the
track strip removed (the platform and its roof come from the track): the box OSM gives doesn't wrap around the train. Other
buildings under a viaduct and tracks in tunnels don't change anything.

**On slopes.** The ground floor sits almost at the height of the uphill side of the slope (at most
30 cm below ground), so no window gets buried; on the downhill side the foundation is left
exposed, like a house on a hillside. As in a real building, the floor is level and a base evens it out on
the downhill side: up to 1.4 m it is a plain plinth; taller, it becomes storeys going down, with windows (the
entrance is on the upper street and there are more floors below), up to about 12 m. A long block or a row of
houses on a slope with more than 3.3 m of drop is stepped instead of standing on a multi-storey base along
its whole length: it is cut into strips across the slope, each with about 2.5 m of drop and at least 5 m
wide, and each strip sits on its own floor, like the houses along an uphill street. Landmark buildings,
icons and raised parts are not cut; the rule `"step_on_slopes": false` (under `buildings`) turns it off.
The slope is measured on the terrain smoothed at neighborhood scale (25 m): a building-sized jump in the
elevation data neither lifts nor steps anything, and there the base stays under 3 m. The ground floor (shop windows or door) follows the sidewalk module by module: if the street drops
a little it extends down to it, and if it drops a lot the whole shop window steps down and plain wall is left above, as
on a sloping street. Signs and awnings move down with their shop window.

Moldings and balconies go in `Details_…` nodes, without collision and left out of the lightweight version of
maps in parts. `--no-facade-details` gives the old flat facades.

**Trees.** Trunk with roots, branches that split, and crowns made of clusters of cutout leaves
(a single texture with transparency for all species), with dark fill in the center.
Palms have leaflet fronds and conifers have tiers of branches with needles. When there are so many trees
that they get lightened automatically (see [Lightweight files](#lightweight-files)), whole clusters are removed
from the crown and the remaining ones grow, instead of deforming it.

![Weathered roofs and palms that keep their crowns at a distance (top); on a hill, the ground floor at sidewalk level and houses leveled on their base (bottom)](docs/techos.jpg)

**Roofs.** No roof is a single color: they have stains and wear that change along the roof
(with the same seamless logic as the ground), a dirtier strip next to the parapet on flat roofs and a
darker lower part next to the eaves on pitched ones. Pitched roofs have a cap over the
ridge and hips and, if the building isn't attached to another, eaves: the roof overhangs 30–45 cm
with its soffit and a fascia board. The gable under a gabled roof is plain wall of the same color
as the facade. Flat roofs have a finish according to OSM's `roof:material` (gravel, membrane,
tiles or green roof); if not stated, according to use, size and climate: membrane on industrial buildings, large shops and
offices (white in hot or Mediterranean climates), sometimes a tiled terrace on low
residential buildings, and gravel elsewhere. The color still comes from what is seen from above. Flat roofs get what is usually there: stair exit, water tank on
residential buildings, air conditioning units, ducts, and rows of skylights on warehouses and large
stores. Houses with pitched roofs get a chimney, except in hot climates. Everything depends on the building's
use, height and identifier, and `--no-roof-details` removes it.

**Rooftops.** Flat roofs on buildings of 3 or more floors, and those of shops, offices and industrial buildings, get
what is seen from above in any city: water tanks on their stands on residential buildings (common
in hot, dry climates, where water arrives at low pressure, and rare where it freezes), banks of
air conditioning units and mushroom vents on offices and shops, extractors on industrial buildings,
ducts, TV antennas and satellite dishes, and from 4 floors up the elevator machine room attached to the
stair housing. They are small shared models (`RoofGear_*` nodes, copies of one model, no longer
drawn beyond 450 m) with a cap of 500 per tile. They aren't placed on a green roof
(`roof:material=grass`, `roof:garden`), with solar panels (in the tag or an OSM solar area on it),
with a helipad or rooftop parking, or next to a mast that OSM already draws on the roof.
Also, depending on use, size and height: the parapet has thickness and coping (0,45–0,95 m on residential and office buildings
from 6,5 m; a taller one on single-story shops, which hides the roof from the street; sometimes a
low parapet on industrial buildings); from 6 floors up there is always a stair housing with an elevator room; warehouses
from 250 m² get rows of roof lights; and some roofs get solar panels in rows facing the
equator (more on industrial buildings and in sunny climates, fewer far from the equator). The tank depends on the country where
storing water on the roof is the norm (Brazil, Mexico, India, Middle East, Andes, etc.; there also on
low houses, smaller) and otherwise on the climate; where solar water heating is common (Israel, Cyprus,
Greece, Turkey, China…) residential buildings get collectors with their tank. Everything is deterministic by `osm_id`, and
`buildings.rooftops` in the rules sets `tanks`, `solar` (probability from 0 to 1 or `"auto"`) and
`max_per_tile`.

**Pavement.** The roadway and sidewalk aren't uniform: over them goes a fine mesh, lifted one to three
centimeters, with a single semi-transparent material (`PavementWear`, `Decals` node) whose texture is a sheet
of 20 drawings (`mapgen/pavement.py`). It has patches of new asphalt and repaired trenches (across or
lengthwise), fine cracks and alligator cracking in the wheel paths, potholes, per-lane wheel tracks (an oil stain in the middle
and two dark tracks along the wheel line, interrupted at intersections), oil stains, round sewer covers and
rectangular manholes, storm drains next to the curb near each corner, and on the sidewalk broken tiles,
stains and utility covers. Paint wears off in patches, with uneven opacity. How much of all that comes from
OSM's `smoothness` if present (`bad` or worse: more cracks, alligator cracking and potholes) and otherwise from the road class
(highways almost new, neighborhood and service streets worn) with a fixed randomness per `osm_id`; the lanes
come from `lanes`, and with `surface=concrete` the roadway is slabs per lane with transverse joints every
`slab_length` meters. There is a cap on loose quads per 100 m square (`max_per_hectare`). It is turned off
with the rule `"decals": {"enabled": false}`; `wheel_tracks` and `paint_wear` turn off the wheel tracks and the worn
paint.

**Asphalt with history.** Asphalt also keeps a record of what has happened to it. Rectangular utility cuts from
the curb toward the center, one every few houses, many on old neighborhood streets and almost none on the large
avenues, which are repaved whole; cracks sealed with tar (fine black lines that snake along) at the
joints between lanes, next to the curb and across, more on worn streets; sewer covers along the centerline
every 60 to 100 m; oil drips and black braking marks where cars wait: before each stop
line (traffic light, STOP, YIELD; more cars queued on main roads), in the curb lane
next to each bus stop (`highway=bus_stop`) and in the bays of paved parking lots
(`amenity=parking`, without a dirt or gravel `surface`). Paint wears mostly where the wheels pass: the
zebra crossings along each lane's wheel line and the stop lines in short pieces under the wheels.
With cobbles or stone (`surface=sett`, `paving_stones`…) there are no asphalt cuts, seals or patches. Everything goes
on the same sheet and the same mesh (about 6 thousand more triangles in central Santiago, radius 250 m); it is turned off with
`"decals": {"history": false}`.

What it costs, measured with the same data: central Santiago (radius 250 m) goes from 14,1 to 20,6 MB and from
186 to 273 thousand triangles; Amsterdam (radius 300 m) from 20,8 to 33,8 MB. Of that increase, about 4 MB are
textures, which in a map in parts are saved only once.

**Baked ambient occlusion.** So that buildings don't look like they're sitting on a scale model, the model
comes with whatever receives less sky darkened, computed only from footprints and heights (no ray tracing, the same
on every run). On walls, by multiplying the per-vertex color (the facade color is preserved): the
base darkens up to 1,5 m above the ground, or above the roof of a lower neighboring volume (tower on a
podium); inside corners, courtyards and narrow passages lose light depending on how much sky the
volumes opposite block; and under the eaves of pitched roofs there is a strip in shade. For this the
walls are split into bands and, only where the occlusion changes along the wall, into columns. On the ground,
`ContactShadows_*` nodes with a fading semi-transparent black texture: a halo of 0,8 to 2,4 m
(depending on height) around each building, a soft blotch under each tree and a shadow under
tall bridges and viaducts; they follow the sidewalk and roadway, cast no shadows and stop being drawn beyond
600 m. The intensity of each part goes in the `ambient_occlusion` rule (`walls`, `corners`, `eaves`,
`ground`, `trees`, `bridges`, `wall_height`, `halo_width`) and `"ambient_occlusion": {"enabled": false}` turns it
off. Since it is already in the model, it also shows with *Mobile* and *Compatibility*; with `mapgen_environment.gd`
Godot's SSAO becomes shorter and softer, for fine detail, and doesn't darken twice. In central Santiago
(radius 250 m) it adds about 2,6 MB (from 25,1 to 27,7) and 70 thousand triangles.

**Contact shadows.** Besides the halo, whatever touches the ground looks grounded: under each car (parked
or in traffic), bus stop, bench, kiosk, street lamp, sign pole, traffic light, power pole, trash can,
bike rack and person there is a soft shadow (`ContactShadows_Objects_*` nodes). It is a single quad per type
of object, the size of what the object rests on the ground (the wheels and low body of a car, the
shaft of a street lamp without its arm, the pillars of a bus stop without its roof) plus a margin, instanced with the
same copies as the object: same rotation, scale and slope, and just above the roadway or sidewalk. All
use one material with a two-cell texture (round falloff for poles and people, rectangle with a uniform
core for cars and benches) and stop being drawn at the same distance as their object. The building
halo is darker right at the seam with the sidewalk (`seam`) without changing further out or adding
vertices; each inside corner of a block or courtyard gets a fan-shaped blotch (`inner_corners`,
larger inside courtyards); and the blotch under each tree takes the width of its crown. The intensities go
in `ambient_occlusion` (`objects`, `seam`, `inner_corners`; 0 turns each part off). In central Santiago (radius
250 m, with cars, traffic and pedestrians) it adds 0,5 MB (from 41,5 to 42,0).

### Ground, grass and plazas

![Plaza, street and meadow with ground variation, grass clumps and plaza paving](docs/calidad.jpg)

- **The ground doesn't repeat.** On top of the texture, which repeats every few meters, there is a per-vertex color
  that changes on a scale of tens of meters: lighter and darker patches and, on grass, drier
  areas. It comes from the world position, so it has no seams between parts of the map and is the same in
  every generation.
- **The ground's real patches.** An open plaza, a parking lot or a campus courtyard no longer
  come out in a single tone: where the satellite image sees the ground, each point is lightened, darkened and shifted
  slightly in hue according to the image color there (smoothed to about 2,5 m) compared with the typical one for
  that ground in that place: worn or new pavement, loose dirt, sparse grass, the shade of the
  trees. With limits (between 0,6 and 1,3 for brightness and ±14 % for hue), and without touching what the image doesn't see
  (under buildings and streets). `"terrain": {"satellite_shade": false}` turns it off.
- **The satellite tint has a limit.** The color seen from above brings the natural ground tone closer,
  but doesn't darken it by more than a quarter or skew one channel more than the others (previously grass came out gray).
- **Grass clumps.** In the countryside (`natural=grassland`, `landuse=meadow`, grass seen in the image
  outside the city) wild grass clumps are scattered. On a city lawn they go only where the mower
  can't reach: along the edge and at the foot of each tree. Never on streets, sidewalks, paths, water or
  buildings. `grass` rule: `{"enabled": true, "spacing": 1.2, "max": 12000}`. In rural Chiloé (radius
  250 m) that is 12 000 clumps, about 75 thousand triangles and 3 MB more.
- **Whole plazas.** An OSM pedestrian area (`highway=pedestrian` or closed `footway` with
  `area=yes`) is paved entirely, not just the strip along its outline. Lawns, planters and fountains
  drawn inside keep their ground. The paving has a darker border along the edge
  and, in plazas over 500 m², a grid of joints every 7 m aligned with the plaza.
- **Ground without flat patches** (`mapgen/soil.py`). Between natural grounds the transition is gradual: each
  patch fades over its neighbor in 1.6 m (opacity per vertex, `Ground_*_soft` materials) and the outline
  undulates with world noise, the same on both sides and across tiles; OSM pavement keeps its
  sharp edge and pavement only seen in the image undulates a little. Unwatered grass fills with dry patches
  according to the climate (`mapgen.climate`) and the `atmosphere` month (Santiago: dry in January, green in July);
  where the image sees the grass, its color takes priority, and the lawns of parks, gardens and sports fields dry out much
  less. Dirt shifts from reddish to grayish and gets patches and grass clumps. Vacant lots
  (`landuse=brownfield`, the bare dirt the image shows in the city, railway land away
  from the rails) get weeds and light litter instead of smooth sand. Unpaved `highway=path`s
  (or with a dirt `surface`) are dirt tracks, and where two footpaths turn over grass
  or one ends near another, the shortcut people wear in appears. Everything uses the existing `Ground_*`
  materials, per-vertex color and noise masks; clumps and litter are copies of a single model.
  `soil` rule: `edges`, `dry_grass`, `sparse_grass`, `vacant`, `trails`, `shortcuts` and caps
  (`max_tufts`, `max_litter`, `max_shortcuts`). In `catalog` mode the edge between painted grounds
  is also irregular.

## Urban detail: signs, awnings, cars and cables

![Shop sign with the store's name and an awning; cars in a parking lot; a pole with its cables](docs/detalle_urbano.jpg)

Everything comes from what OpenStreetMap already knows about the place, using rules that work anywhere:

- **Signs.** Each named shop (a shop point inside a building, or the building itself) gets a sign with
  that name above its shop window, on the wall facing the street; several shops on the same frontage are
  placed side by side. A building with shops inside also gets its ground-floor band of shop windows. With
  `--night-lights` the signs glow. The name is written with a system font if one is available; otherwise,
  without accents. Names in scripts that need letter shaping (Arabic, Hebrew, Devanagari, Thai…) use
  `name:en` or `int_name` if they exist; otherwise that shop is left without a sign rather than with a
  badly written one. Limit: rule `shop_signs.max` (160).
- **Brand logos.** A shop with `brand:wikidata` (almost every chain in OSM has it, thanks to the Name
  Suggestion Index) shows the brand's logo on its sign instead of the written name: it is looked up in
  Wikidata (property P154) and downloaded from Wikimedia Commons, which only stores freely licensed files.
  The sign takes the logo's proportions, on a white, dark or logo-background panel, whichever fits best.
  The license and author of each logo are recorded in `attribution` in the `.json`; the trademarks still
  belong to their owners. With no logo, or with `"shop_signs": {"logos": false}`, the written name returns.
  Each logo sign is listed in `stats.brand_signs` (brand, position, width, height and facing direction).
- **Shopping malls and anchor stores.** The mall shows its name or logo in large letters above the
  entrance canopy, even if OSM draws it as a site with separate buildings. Its anchor stores (department
  stores, supermarkets, home improvement stores, furniture stores, cinemas) show up on the wall closest to
  them with a large sign high on the facade, even if they are drawn inside; up to 8 per mall.
  The same goes for an anchor store in its own building of more than 1,500 m², even if OSM marks it only as
  a point or an area with no building on top. A large sign only goes on a wall with at least 15 m of clear
  space in front: if the wall closest to the street faces another building, the name moves to another
  visible wall.
- **Pylon signs.** The mall and each large store with its own building get, if there is a front yard or
  parking lot between the building and the street (12 m or more), a pylon sign with its logo on both sides,
  on two posts, about 10 m from the nearest main street (not from a parking-lot aisle).
  `"shop_signs": {"totems": false}` turns them off.
- **The logo glows at night.** On a dark panel only the letters light up, like illuminated channel
  letters; a light panel is a lightbox and glows only slightly, so the logo stays readable.
- **Corporate facades.** A whole building with a single brand (an anchor store with its own building, a
  chain store that occupies the entire building) gets a band in its logo's color under the eaves, like
  chain-store facades; the sign goes under the band. With two or more brands there is no band.
  `"shop_signs": {"brand_bands": false}` turns it off.
- **Institution logos.** Universities, institutes, schools, hospitals, public buildings, museums and
  hotels show their owner's logo high on their main building: it is taken from `operator:wikidata`
  or `wikidata`, and if there is none, Wikidata is searched for the operator or the start of the name
  («Inacap Santiago Sur» → «Inacap») among items with a logo in the same country; a name that matches two
  different items is discarded. Up to 30 per map; `"shop_signs": {"institutions": false}` turns them off.
- **Awnings.** Over some shops, more often over cafés, restaurants, bakeries and greengrocers; plain
  or striped. Turned off with `"shop_signs": {"awnings": false}`.
- **Parked cars** (`--parked-cars`, off by default). They go in the parking strips the street has tagged
  (`parking:left`, `parking:both`…) and in parking lots (`amenity=parking`), arranged in rows. They use the
  models in `mapgen/vehicles.py` (sedan, hatchback, SUV, pickup, van and a few taxis; see "Vehicles"
  below), without collision; the rule
  `parked_cars.occupancy` (0,6) sets what fraction of the spaces is occupied and `parked_cars.max` (500) the
  limit. Their positions are stored in `furniture.parked_cars` in the `.json`, and with `--models` they are
  replaced by your own models (`car_sedan_1.glb`, `car_hatch_3.glb`, `car_van_2.glb`…).
- **Cars along the curb** (with `--parked-cars`). What OSM says about each side takes priority, in both the
  new scheme (`parking:left/right/both`) and the old one (`parking:lane:*`): `no`, `no_parking`, `no_stopping`
  or `separate` leave the side empty; `half_on_curb` and `on_curb` put the cars up on the curb or the
  sidewalk; a tagged strip that doesn't fit next to a facade is parked inside the roadway. Without tags a rule
  applies: parallel parking, at the edge of the roadway, on `residential`, `living_street`, `unclassified` and
  `tertiary` streets with a sidewalk and enough width to leave a clear through lane (one row on the driving
  side if two don't fit); never on expressways, primary or secondary roads, roads over 60 km/h, or on a bike
  lane or bus lane. There is always 5 m left clear from the corner, from the mouth of an alley or driveway
  (`highway=service`, `amenity=parking_entrance`), from crosswalks and traffic lights, from fire hydrants and
  on the bus stop side. Occupancy changes from one block to the next (some sides empty, gaps between cars),
  always the same for the same `osm_id`. Everything is tuned in `parked_cars.curbside` (see
  `mapgen/curbside.py`).
- **Traffic** (`--traffic`, off by default). Cars, vans, buses and trucks in the lanes, taken from the same
  street graph as `_grafo.json`: each vehicle drives in a lane for its direction, on the side that matches
  the country (left in the United Kingdom, Japan, India, Australia…; or whatever `driving_side` says on the
  road), facing the direction of travel and respecting `oneway`. Density follows the road hierarchy
  (motorway, trunk and primary full; alleys almost empty), buses run where OSM `route=bus` routes pass
  (separate, optional query), on `busway` and on roads with a bus lane, and trucks on large roads and
  never with `hgv=no`. Nothing in tunnels, covered passages, roundabouts, parking-lot aisles, or on
  intersections and crosswalks; at a red light (one of the two phases of each intersection, fixed per
  intersection) a stopped queue forms before the stop line. A vehicle that would stick out of the drawn
  roadway is discarded, and if there are cars parked on the roadway the outer lane shifts toward the
  centerline. They are copies of a few lightweight models (the same as the parked cars, plus buses,
  trucks and motorcycles, replaceable with `--models`), with a per-tile limit (`traffic.per_tile` per
  `traffic.tile` m square, or the `--tiles` size) and an overall limit (`traffic.max`). In the `.json`,
  `furniture.traffic` lists each one with its graph segment (`edge`), direction (`forward`), lane (`lane`,
  0 is the one closest to the centerline), lateral offset (`offset`, m to the right of the direction of
  travel), distance in meters from the `from` node (`s`), suggested speed (`speed`, m/s) and whether it is
  stopped: with that, Godot can keep moving them along the graph.
  No vehicle overlaps another (see `mapgen/vehicle_boxes.py`): within the same lane the gap grows with the
  length of the longer of the two (a bus leaves more room than a car; in a queue, little more than the
  bumper-to-bumper gap); no one ends up inside an intersection or on the other street where two meet at a
  sharp angle (the intersection zone is lengthened according to the angle); and finally a check with
  oriented boxes (length, width and height, rotated to the heading) of every vehicle in the scene removes
  those that touch another one (including from different lanes or streets, in curves and junctions), a
  parked car, a bus stop, or the slab of a bridge or viaduct deck that comes down to them; a vehicle on a
  bridge does not collide with one passing underneath. In one part of a map split into parts, or of a
  corridor, only those that fit entirely are kept, so they don't overlap with those of the neighboring
  part. `stats.traffic_removed` counts the removed ones by cause (`vehicles`, `obstacles`, `decks`,
  `junction`, `carriage`, `border`), and `stats.parked_cars_removed` the parked cars that overlapped each
  other (two parking lots drawn on top of each other, a parking strip next to a parking lot) or a bus stop.
- **Vehicles** (`mapgen/vehicles.py`, for traffic and parked cars). Procedural models with the
  proportions of each segment: sedan (4,6 m), hatchback (4,05 m), SUV (4,65 m, taller and with more ground
  clearance), pickup with an open bed, taxi, delivery van, light box truck with cab-over engine and dual
  rear wheels, 12 m city bus and motorcycle with rider. They have wheels with rims inside wheel arches (the
  body is cut out above each axle with a dark backing behind it), windshields and dark windows in their own
  glossy material (`CarGlass`), headlights, taillights, bumpers, mirrors and pillars; the bus has its band
  of windows with mullions, a route sign and two doors on the sidewalk side (on the left where traffic
  drives on the left). They are about 290 triangles per car (180 with `vehicles.detail: "low"`), copies of
  one model per type and color, and stop being drawn at 600 m (`Traffic`) or 450 m (`ParkedCars`). The
  mix is a general rule: a base share per type (`vehicles.mix`), multiplied by road type
  (`vehicles.street`: more taxis on avenues, fewer in alleys) and by OSM zone (`vehicles.zones`: in
  `landuse=commercial`, `retail` and `industrial` there are more vans, trucks and pickups), with the
  country's own share where it is known (`vehicles.country`: more pickups in the United States, more
  motorcycles in Southeast Asia). Colors follow the real vehicle fleet (one third white, then black, gray
  and silver, a few blue and red, almost no bright colors; vans almost all white). The taxi takes the
  country's style (`vehicles.taxi`: yellow, black with a yellow roof, black, ivory…) and the bus the
  `color` of its OSM route (`bus_e2001a`) or, if there is none, the country's livery (`vehicles.bus`) or
  a generic one. The models are named `car_sedan_1`, `car_suv_3`, `car_pickup_2`, `car_van_1`,
  `car_taxi_yellow`, `moto_2`, `truck_4`, `bus_1` or `bus_<color>` (`_izq` with doors on the left) and are
  replaced with `--models` by your own models (`car_sedan_1.glb`, `car_hatch_3.glb`, `car_van_2.glb`…).
  Where OSM doesn't tag parking, none appear: they are not invented.
- **[International fleet](docs/fleet/README.md)**. Use `--visual ultra` for detailed interiors, commercial vehicles,
  motorcycles and bicycle racks. See the [local bus workflow](docs/fleet/bus-local.md) for regional keys and custom LODs.
  Both guides are in Spanish.
- **Pedestrians** (`--pedestrians`, off by default; see `mapgen/pedestrians.py`). Low-poly human figures
  (about 230 triangles): standing, walking, with a bag and child, each in six outfits with vertex colors,
  copied with their own height (1,55 to 1,85 m for adults). They walk along sidewalks and footpaths; they
  wait facing the street at bus stops and on each side of crosswalks; they are spread across squares
  (`highway=pedestrian` with `area=yes`, `place=square`) and open-air platforms, at the height of their
  floor. There are more people near shops (`shop`, `amenity`), stations and bus stops, few on residential
  streets and none on motorways, railways, bike lanes, roofs or inside buildings; no one stands on a tree,
  bench, pole, bus stop or car. Everything is deterministic (the randomness comes from the `osm_id` and the
  position). The `pedestrians` rule sets the overall limit (`max`, 400), the per-tile limit (`per_tile`,
  40, in tiles of `tile` = 100 m or the `--tiles` size), the base probability per street type (`streets`)
  and how much shops, stations and bus stops attract people; `"pedestrians": {"enabled": false}` turns
  them off even if `--pedestrians` is passed. They go in the `Pedestrians_<silueta>_<tenida>` nodes
  (material `People`, no collision, visible up to 160 m) and their positions in `furniture.pedestrians`
  in the `.json` (position, rotation, silhouette and place); with `--models` they are replaced by your own
  models (`person_walking_1.glb`, `person_child_2.glb`…). Without `--instancing` they add about 10 kB per
  person to the `.glb`. They are unrelated to the bronze statues on monuments, which are still
  `MonumentBronze`.
- **Power lines.** Towers, poles and cables of `power=line` and `power=minor_line` lines, with the look
  given by their voltage and country (see [Power lines](#power-lines)).
  There is only a support where OSM has drawn a pole or tower; loose poles without a line are joined to
  their neighbors if they are at a typical spacing and the cable doesn't cross a building. The data comes
  from a separate, optional query: if it doesn't respond, the map is built anyway, without cables. In
  cities the power grid is rarely in OSM: there, neighborhood poles are inferred (see *Neighborhood
  overhead wiring*).

- **Street lights by street type** (`mapgen/luminaires.py`). Each street lamp has a style, a model shared
  by all its copies (`Lamps_<Estilo>` nodes): 12 m poles with a long arm on motorways, 10 m on avenues,
  double-arm poles on the central median of dual carriageways, short poles with a short arm on
  neighborhood streets, ornamental lamp posts with a lantern in historic centers (five or more buildings
  with `heritage`/`historic` or cobblestone streets nearby), squares and pedestrian streets, and
  pedestrian lamps with the light at the top along park paths (and those with `lit=yes`). A
  `highway=street_lamp` node takes priority with its tags: `support`/`lamp_mount` (wall, utility pole,
  cast iron, pedestal), `light:count` (double arm), `height` (the copy is scaled), `lamp_type` and
  `light:method` (sodium, LED…, which set the color of its light). Those placed by the rule are spaced in
  proportion to their height (the `lamps` value of each road applies to `lamps.height`) and placed on one
  side if the roadway is no wider than the height, staggered up to 1,5 times the height and facing each
  other beyond that. A neighborhood street lamp that falls where an overhead-wiring pole goes is mounted on
  it: only the arm (`LampBrackets_Bracket`), without its own pole. The `.json` counts `lamp_styles` and
  `lamps_mounted`, and `lights.styles` gives the style of each light.

- **Small street furniture.** Trash cans (`amenity=waste_basket`), bicycle parking
  (`amenity=bicycle_parking`, with some bicycles according to its `capacity`), mailboxes (`amenity=post_box`,
  in the color of the country's postal service; red if unknown) and drinking fountains
  (`amenity=drinking_water`), where OSM has them. Since almost no city has all its trash cans mapped, one is
  added next to each bus stop and to one out of every two benches that doesn't have one within 15 m
  (`"street_items": {"generated_bins": false}` turns this off). Separate, optional query; limits
  `street_items.max` (600) and `max_bikes` (200). Nodes `WasteBins`, `BikeParking_*`, `PostBoxes` and
  `DrinkingFountains`.
  Nothing lands on a tree trunk, inside a wall or on the roadway: whatever OSM leaves in the middle of the
  street moves to the nearest sidewalk, and a bike rack slides along the sidewalk until it fits, or holds
  fewer bicycles (always at least one), and only goes where the ground under it is nearly flat (15 cm of
  height difference). It is not placed on a sidewalk narrower than its depth (1,8 m).

All street furniture rests on the ground without sinking into it, also at the edge of the sidewalk or on a
slope, and this also applies to your own models from `--models`. Things that follow the slope in real life,
cars and bike racks, tilt with it: a plane is fitted to the ground under their footprint and they are
raised just enough that no wheel ends up underground (with a limit of 35 % tilt). Things that are planted
plumb (street lamps, poles, traffic lights, benches, trash cans, mailboxes) stay vertical, resting on the
highest point of the ground under what touches it.

![Cars parked on a steep street in San Francisco, tilted with it](docs/pendiente.jpg)

  ![Bike racks in Amsterdam next to the canal trees](docs/mobiliario.jpg)

Signs and awnings go in the `Details_*` nodes (no collision, left out of the far view of maps split into
parts), with the materials `ShopSigns` and `Awnings`; cars in `ParkedCars_<modelo>_<color>`; pedestrians in `Pedestrians_<silueta>_<tenida>`.

### Squares, sports courts and street details

![Rows of graves in a cemetery, a tennis court, a speed bump and a street name sign post](docs/detalles.jpg)

More things that OSM already tags, with the same rule all over the world (rule `details`, turned off along
with `--no-urban-details`):

- **Parking lots** (`amenity=parking`): the lines of each space, exactly where the `--parked-cars` cars
  park.
- **Sports courts** (`leisure=pitch`): the lines according to `sport` (soccer, basketball, tennis or padel),
  with goals, hoops or a net, and the playing surface in the color of its `surface` (clay, concrete,
  synthetic…); a grass one stays grass.
- **Playgrounds** (`leisure=playground`): swing, slide and seesaw, one per 70 m² (up to four).
- **Cemeteries** (`landuse=cemetery`): headstones and crosses in rows with aisles, without going into the
  chapels; limit `details.max_headstones` (3000).
- **Fountains** (`amenity=fountain`): stone basin with water and a jet, the size of the area if OSM draws it.
- **Monuments** (`historic=memorial`/`monument`, `tourism=artwork`): statue on a pedestal, obelisk,
  column, sculpture or stele according to `memorial` and `artwork_type`. Plaques (`memorial=plaque`) and
  anything inside a building are not drawn.
- **Speed bumps** (`traffic_calming`): across the whole roadway, with yellow and black stripes.
- **Level crossings** (`railway=level_crossing`): a crossbuck on each side, before the tracks.
- **Fire hydrants** (`emergency=fire_hydrant`, in the color of their `color`), on the sidewalk even if OSM
  leaves them in the street.
- **Subway entrances** (`railway=subway_entrance`): a post with a blue cube, with the network's logo
  (`network:wikidata` or `operator:wikidata` of the station or the entrance, Wikidata logo P154) on the four
  faces of the cube and the name of the nearest station (400 m or less away) on a plate below it; if the
  entrance is inside a building, the name goes above the opening. Open-air platforms get a name plate every
  45 m, readable from the platform and from the train, with the logo next to it (rule `station_signs`).
  With no named station nearby, no name is invented.
- **Street names**: at each intersection of two named streets, a post on one corner with two plates, each
  one along its street. Blue by default, green in the United States, Canada and Australia, white in the
  United Kingdom (`street_names` in `country_styles`). Names are written without accents; one in another
  script uses `name:en` or `int_name`, and if there is none, that corner gets no post.
- **Japanese STOP signs**: red triangle pointing down (`stop_shape` in `country_styles`).
- **House numbers** (`addr:housenumber` of the building or of a point in it): a blue plate with the number
  2,3 m above the ground, at the door if OSM marks it on the outline, or otherwise on the wall facing the
  nearest street (`house_numbers` in `country_styles`: blue, white or black; rule `details.house_numbers`).
  Node `HouseNumbers`; up to 1500.
- **Towers and chimneys** (`man_made`): lattice masts and antennas (with red and white stripes from 45 m),
  brick chimneys, elevated water tanks, concrete towers and flagpoles with their flag, at the height given
  by `height` or a typical one. A mast or flagpole on a flat roof goes on top of the building.
- **Solar panels** (`generator:source=solar`): in rows tilted toward the sun (south in the northern
  hemisphere, north in the southern), on flat roofs and in solar farms. They are not drawn on a pitched
  roof.
- **Outdoor stairs** (`highway=steps`): steps about 16 cm high that rise with the terrain, with collision.

What comes from the separate query (speed bumps, level crossings, hydrants, fountains, monuments, subway
entrances, towers and solar panels) is
optional: if it doesn't respond, the map is built anyway. Everything goes in the nodes `CityDetails-col`,
`StreetDetails-col`, `Structures-col` (with collision), `SolarPanels`, `GroundLines`, `Courts-col`,
`FountainWater` and `StreetNames`; trees, grass and street furniture are not placed on top of them.

### Graffiti and wear stains

Paint sits 6 mm off the wall and stains sit 3 cm off it. Both share one translucent material
(`Grime`) and a 1024² atlas with 40 original designs per region plus stains (`mapgen/grime.py`).
**Graffiti**: tags, bubble letters and abstract pieces (random strokes, with no readable text, brands or
names) at person height on warehouses, blank walls, boundary walls, viaduct walls, bridge ramps and
piers; on a party wall, above the low neighbor's roof. There is more next to railways, under and near
bridges and in industrial zones (`landuse=industrial|railway`), little in residential areas and none on
landmark or iconic buildings, temples, heritage buildings, offices and glass, or in front of shop windows.
**Stains**: streaks and soot under the cornice and at the top of party walls, runoff under the window
sills (where the facade's windows actually are), splashed dirt at the base of walls and soot on bridge
piers and fronts. Everything comes from the osm_id seed (or from the position, for structures), so the
same map always gives the same result. It goes in the `Grime_t*` nodes (128 m tiles that Godot stops
drawing at 260 m and that cast no shadows). Rule `grime`: `enabled`, `graffiti` and `stains` (they
multiply the density) and `max_decals` (limit, 8000).

Graffiti also covers generated trackside concrete. Only blank industrial panels and exposed
party walls qualify on buildings. OSM artwork points protect existing works and influence nearby
density. Every drawing is generated. Set `{"grime":{"graffiti":0}}` in `--rules` to keep stains only,
or use `{"grime":{"exclude_ids":[123,456]}}` to protect specific OSM objects.
See [fixed-camera comparisons and coverage](examples/graffiti/revision.md).

**Wear by age** (`mapgen/weathering.py`). Each building has an age: the one from OSM (`start_date`,
`building:start_date`, `construction_date`) or, if missing, a plausible one based on the type, facade style
and height (recent glass tower, old brick warehouse or temple) blended with the median of neighbors that
have a date within 200 m; the variation comes from the osm_id. Wear grows quickly in the first decades and
then levels off, and is almost zero on new buildings and on glass. With it, the following increase: the
splashed dirt on the lower part (higher on old buildings), the streaks under cornices and party walls, the
runoff under window sills, the damp stains at the base and the fading of the wall's vertex color (except
for color seen in photos, which already comes weathered).
The climate (`mapgen/climate.py`) decides the kind: where it rains, more streaks and damp with green
algae; where it is dry, earthy dust and more sun-fading. It adds no textures: it uses the atlas and the
`Grime` material, tinted by vertex color. `stats.building_ages` counts where each age came from (`osm`,
`vecinos`, `tipo`); turned off with `grime.weathering: false`.

## Facade color from photos

The tool looks for street-level photos around the point, works out which building appears in each part
of each photo and takes the wall color from there, discarding sky, vegetation, windows and shadows.
Where there are no photos and no `building:color`, the color comes from `mapgen/wallcolour.py`: the tone
of the exposed material if OSM states it (`building:material` or `building:facade:material` = `adobe`,
`stone`, `sandstone`, `limestone`, `granite`, `marble`…); otherwise, a regional palette based on the
climate (pastels in the tropics, whites and ochres in the Mediterranean and the desert, earthy reds and
yellows in the cold north, grays and creams in temperate climates), shifted toward warm or neutral
according to the tone of the neighborhood's roofs in the satellite image.
Two adjacent buildings never get the same palette color, while blocks of the same complex (same type,
footprint, height and `start_date` decade, within 22 m) share a color with very little variation; older
buildings come out somewhat darker and newer ones somewhat lighter. Everything is deterministic per
`osm_id`. Glass, brick, concrete, metal, wood and landmark buildings with a photo keep their color. With
the rule `buildings.colors_by_region: false` you get the old neutral palette back. If the color seen is
that of exposed brick (red, orange or brown with medium saturation and lightness) and OSM doesn't state
the material, the facade is drawn as brick (`stats.brick_from_photos`).

Anything that neither OSM nor the photos say can be set by hand, object by object, with the `tags` rule in
the `--rules` file. For example, the Inacap campus on Camino Agrícola:

```json
{"tags": {"way/39611831": {"building:material": "brick"}}}
```

It works for any tag (`height`, `roof:shape`, `building:color`…); an empty value deletes it. If the
object is a site and not a building (a campus, a hospital, a shopping mall), its `building:*` and `roof:*`
tags are passed on to each building inside that doesn't say otherwise in OSM. The
best long-term fix is to add it to OpenStreetMap, where it helps everyone.

- **Panoramax** is always used; it is open and needs no key. Its coverage is very uneven: good in France and parts of Europe, sparse almost everywhere else.
- **Mapillary** has much more coverage. Create a free token at
  [mapillary.com/dashboard/developers](https://www.mapillary.com/dashboard/developers) and pass it with
  `--mapillary-token`, in the `MAPILLARY_TOKEN` variable or in the «Fotos de Mapillary» field of the interface.
  The tool doesn't ship with any token: each person uses their own. It is not written to the `.glb` or the
  `.json`; the interface stores it in the browser only if you check «Recordarlo».

From the photos (from either source) the tool gets, in addition to the color, what is visible in a
vertical column of each facade:

- **Floors:** the rhythm of windows and spandrels above the ground floor gives the floor height (between
  2,6 and 4,5 m). If OSM has no `building:levels`, the facade is drawn with that height (`levels_from_photos`).
- **Windows:** the fraction of the facade that is opening or glass chooses the window type for a home:
  a lot, wide horizontal windows; little, small vertical ones (`windows_from_photos`).
- **Signs:** the dominant saturated color between 2,6 and 4,6 m, the ground-floor sign, colors the
  sign of that building's shops that have no logo, with white or black letters, whichever reads better.

## Catalog ground and roofs

The satellite photo has everything that was there that day baked in: tree canopies, cars, shadows,
leaning buildings. That is why **it is not used as a texture**. It is used as a reference, and the ground
is painted with its own textures:

1. If OpenStreetMap says what is there (a park, a beach, a square, a crop field, a parking lot), that takes priority.
2. If not, the image is examined around each point, ignoring buildings, streets, water and shadows:
   green is grass, warm tones are dirt or sand, gray is pavement in the city and rock outside it.
3. Where the image doesn't show the ground, the nearest one is used; and if there is none, pavement in the
   city or the most common ground in the area in the countryside.

Each natural ground type also takes on the **local tone** (yellowish grass in dry areas, reddish dirt
where it is reddish), taken from the average color of the image, not from its pixels. The same goes for
roofs: the type (tiles, metal, slate, flat) comes from `roof:material` or from the color seen from above,
and the texture comes from the catalog.

### Materials with relief

By default (`--ground tiled`) the ground is not an image stretched over the terrain: each ground type is
a **repeating material** every 2 m or so, with color, relief (normal map) and roughness. That way it looks
sharp even with the camera at human height, and the file doesn't grow with the size of the map. The most
common ground in each tile covers the whole terrain and the others go on top as patches (`Ground_x_y`).
Roofs, roadways, sidewalks and concrete use materials of the same kind.

The textures come from [Poly Haven](https://polyhaven.com) and [ambientCG](https://ambientcg.com), both
under the CC0 license (they can be redistributed without conditions). They are downloaded the first time
and kept in the cache. Offline, or with `--no-download-textures`, the textures generated by the tool
itself are used.

To use your own, pass a folder with `--textures`. Each material looks for `nombre.jpg` (or `.png`),
and optionally `nombre_normal.jpg` and `nombre_orm.jpg` (occlusion in red, roughness in green, metal in
blue). The names are: `grass`, `forest`, `scrub`, `farmland`, `dirt`, `sand`, `rock`, `gravel`,
`paved`, `concrete`, `snow`, `asphalt`, `sidewalk`, `roof_tiles`, `roof_slate`, `roof_metal`,
`roof_flat`, `container_steel` (shipping containers) and `ship_paint` (ships and cranes). A `sizes.json` file (`{"grass": 3.0}`) states how many meters each one covers.

Use OpenGL (+Y) normals. Separate grayscale `name_ao`, `name_roughness` and `name_metallic`
maps are also supported. A packed `name_orm` takes precedence. Repeating ground and roof
surfaces fill missing maps. See [Godot results and exclusions (Spanish)](docs/pbr/README.md).

`--ground catalog` goes back to the previous version: one painted image per tile, with smoother
transitions between ground types but blurry up close.

The `.json` reports what share of the visible ground ended up with each material (`ground.surfaces`).
Since the image no longer goes inside the model, the file doesn't redistribute satellite photos. If you
prefer the previous result, `--ground satellite` (or the «Foto satelital» checkbox in the interface)
brings it back.

## In any country

![Westminster in London and the Île de la Cité in Paris](docs/mundo.jpg)

- **Driving side.** It is inferred from the country of the chosen point (the United Kingdom, Japan, India,
  Australia and others drive on the left), and it decides where traffic lights and bus stops go. It can be
  set with the `driving_side` rule.
- **Names in any language and script.** Landmark buildings are matched with Wikidata by comparing all
  their names (`name`, `name:en`, `name:ja`…), with or without accents.
- **Units.** Heights and widths are understood in meters or in feet.
- **Quality depends on the place.** The result depends on how much detail OpenStreetMap has there: in a
  European or Japanese city there are heights, roofs and trees; in a poorly mapped area there will be
  streets and few buildings, and the ground will come almost entirely from reading the image.

## Where OpenStreetMap has little data

In many rural areas OSM only has the roads. So that the model doesn't come out empty, what is missing is filled in like this:

- **Buildings:** footprints are queried from the open *Global ML Building Footprints* catalog (more than a
  billion buildings worldwide, detected automatically in aerial imagery). Only those that don't overlap an
  OSM building are added. Small ones are treated as houses, with a hip roof.
- **Trees:** canopies are recognized in the image (dark, rough green, versus grass, which is smooth)
  and a tree is planted every 7 m inside them (9 m in the city). The default species depends on the
  latitude: palm trees only in warm areas and more conifers far from the equator.
- **Roads:** outside the city, a minor road without a `surface` tag is checked in the image; if it looks
  light or earthy it becomes gravel, without road markings.
- **Rural surroundings:** no sidewalks or street lamps unless OSM indicates them (`sidewalk`, `lit=yes`),
  and ground without data is not assumed to be pavement. The setting is inferred from how much is built
  up; it can be set with the `context` rule.

![Rural area of Chiloé: reference image and generated model](docs/rural.jpg)

On the left, the image used as a reference; on the right, the model. In OSM this area only had the
three roads: the 22 houses came from the footprint catalog and the 2.843 trees from reading the image.

## Landmark buildings

Buildings that people recognize are handled separately. The tool detects them by their OpenStreetMap
tags (and by the site that contains them: everything inside a hospital, a campus, an airport or a port
inherits the type) and gives them:

| Type | Facade |
|---|---|
| Temples, civic buildings, museums and heritage buildings | Stone with arched windows and cornices |
| Hospitals and education | Institutional, with bands of windows |
| Shopping malls and supermarkets | Blank walls with shop windows on the ground floor |
| Terminals, stations and hotels | Glass and panels |
| Ports and hangars | Industrial |

It also looks up each building in **Wikidata**, by its `wikidata` tag or, if it doesn't have one, by
name and proximity (up to 250 m). From the entry it gets the height and number of floors when OSM
doesn't have them, the material (brick, stone, glass…), the architectural style and a **reference
photo** from Wikimedia Commons. The facade color is taken from that photo, as long as it is an exterior
daytime photo. The order of trust for color is: OSM tag, reference photo, street photos, palette.
The Wikidata height is read normalized (in meters even if it was entered in feet).

**What each one is missing.** In the `.json`, each building in `landmarks` has `missing` (what wasn't
known: height, material, color, roof shape, Wikidata link, with the OSM tag that would provide it),
`data_score` (from 0 to 1) and `edit_url`, which opens the OpenStreetMap editor right there. Adding that
data to OSM improves the map for everyone, and the next generation already uses it. The `notes` say how
many are incomplete.

![Historic center: stone facades on heritage buildings and glass on the towers](docs/emblematicos.jpg)

**Roofs** are no longer always flat: OSM's `roof:shape` is respected (gabled, hipped, pyramidal, dome,
barrel vault, skillion, mansard, half-hipped...), with `roof:height`, `roof:levels` and `roof:angle`,
and, where missing, a rule per type (`buildings.default_roofs`): churches gabled, houses hipped. Very
large, very tall or very irregular footprints stay flat. Roofs with straight slopes are built as exact
planes over the rectangle that encloses the footprint (two triangles per slope on a rectangular house);
if the footprint is too irregular for that, it falls back to the general method or to a flat roof.

Also:

- **Untyped houses.** A small, low `building=yes` building is treated as a house (pitched roof) outside
  the city; inside it, only if a tiled roof is visible from above.
- **The default roof depends on the climate** (see [Vegetation by climate](#vegetation-by-climate)):
  flat in hot deserts, gabled and steeper where it snows, hipped and shallower in the tropics. Disabled
  with the rule `buildings.roofs_by_climate: false`.
- **Varied roofs** (`mapgen/roofs.py`). Mansard (`mansard`), half-hipped (`half-hipped`), gambrel
  (`gambrel`) and saltbox (`saltbox`) roofs are also built, as a minimal set of exact planes;
  `roof:orientation=across` and `roof:direction` rotate the ridge (and on a skillion roof they set which
  way the low side faces). `roof:material` chooses tile, corrugated metal/zinc (`metal`, `tin`, `zinc`,
  fiber cement), slate, asphalt shingle (`asphalt_shingle`, or `asphalt` on a pitched roof), concrete
  slab, membrane, thatch, glass or green roof, and `roof:color` the color. If OSM says nothing, each
  house (seeded by `osm_id`) varies the shape the rule gives (gabled or hipped, half-hipped, pyramidal if
  square, skillion if it is a small annex, gambrel in cold climates); industrial buildings and warehouses
  up to 2.500 m² can be low gabled or barrel vaulted. The material comes from the tone seen from above
  (reddish: tile; even light gray: zinc; dark: shingle or slate; light flat slab: concrete), from the size
  (large industrial buildings and warehouses never get tile) and, with no image, from the climate, with a
  typical color for the material. The pitch follows the material: low for zinc, steeper for slate,
  shingle and thatch. The new textures (shingle, slab, thatch, glass; corrugated metal with relief) are
  one material per type, shared by all buildings. Roofs of icons, landmarks and standalone roofs don't
  change shape.
- **Raised parts.** `min_height` and `building:min_level` lift the part and it is closed off underneath.
- **Commercial ground floor.** If the building has `shop=*`, is `retail`, `commercial` or `supermarket`,
  or has a restaurant, café, bank or hotel, its first floor gets shop windows with signs. A shop point
  drawn inside the building also counts, when the OSM query includes them.
- **Roof details.** Parapet on flat roofs, and equipment boxes (and the elevator machine room on tall
  buildings) on large flat roofs: 10 triangles per box.

![Gabled and hipped roofs, parapets, rooftop equipment and shop windows](docs/techos.jpg)

Everything in this list is removed with `--no-roof-details`. Landmark buildings get no parapet or equipment.

### Churches, mosques, skyscrapers, malls and monuments

Besides material and color, each iconic building gets the pieces that make it recognizable, through
rules that work in any country (details in [docs/reglas.md](docs/reglas.md#edificios-icónicos-buildingsiconic)):

- **Temples.** Bell towers with openings and a top according to the style (Gothic spire, Baroque dome,
  Orthodox onion dome), a dome over the crossing, portal and rose window; mosques with a dome on a drum
  and minarets; pagodas and eaves in East Asia; shikhara on Hindu temples. If OSM already draws the tower,
  that one is used and it gets the bell tower openings and its top.
  A church with a round or very irregular footprint (circular, octagonal, a very open cross), which has
  no nave to follow, gets its bell tower on the outline on the street side, half set into the wall.
  Domes and onion domes (`roof:shape=dome` or `onion`) on a round footprint, typically a building part
  drawn in OSM, are drawn as smooth solids of revolution, and the onion dome bulges out over its base like
  a real one, with a pinnacle.
- **Skyscrapers.** Setbacks, double-height lobby, spire, antenna or helipad, and a crown lit up at night.
- **Shopping malls.** Entrance canopy and glazed entrance facing the street, the name in large letters,
  bollards, skylights or rooftop parking. Covered markets get a metal roof with a glazed lantern.
  Stadiums (`leisure=stadium`, `building=stadium`/`grandstand`) get stands sloping toward the field,
  rows of seats and floodlight towers: 4 at the corners, 6 from 15.000 spectators and 8 from 40.000
  (`capacity`; without that data, based on the size of the stands). With `covered=yes` the stands get a
  roof on columns; with `covered=partial`, only those on the long sides.
- **Monuments.** Statues with arms and legs, equestrian statues, obelisks and columns on steps,
  with a bronze plaque, chains and spotlights that light them up at night. Colossal statues stand at
  their height on top of the building that serves as their pedestal. Triumphal arches have their opening.
- **Glass towers.** If OSM draws the top as a very tall pitched roof, it looks like facade.

![Mosque in Cairo, skyscrapers with setbacks in New York, cathedral in Mumbai and monuments](docs/iconicos.jpg)

`stats.iconic_buildings` in the `.json` lists each one with its type, style and pieces.

The `.json` lists each landmark building with its link to the photo and to the Commons category with the
most photos, intended for anyone who wants to replace it later with a handmade model. With
`--save-references` the photos are also saved in a folder next to the model; each one has its own
license and author.

## Level water

![River at a level between its quays, and Mediterranean vegetation with cypresses](docs/agua_clima.jpg)

Open elevation data brings noise over the water and along the shores. Before anything is built, each body of
water gets its level and the terrain underneath is corrected (`mapgen/water.py`):

- **Sea, lakes, reservoirs, ponds and canals** are flat, at a single level per body: the low end
  of what is read along the shore (or in the interior, if the elevation already has it flat). The sea goes at 0, unless
  the coast reads far from 0 (an inland sea). Waters connected by a channel, or separated only by
  a bridge, share a level if their readings differ by less than 2.5 m.
- **Rivers and streams** follow a profile that only goes down along the channel, without the steps from the noise.
  On wide rivers the slope is limited (a river 60 m wide does not drop 2 m in one block), but a
  drop of more than 3 m is kept.
- **Impossible widths:** a waterway drawn as a line with a `width` larger than is believable (120 m for a canal,
  1500 m for a river, 30 m for a stream or a ditch) is a units error in OSM, such as `width=3000` in
  millimetres, and the typical width is used instead; previously it flooded the whole map.
- **Shores fit:** every terrain cell that touches water sits at the water level, so there are no gaps
  and no water climbing up a slope. The bed stays sunk below open water.
- **Low coast** (`mapgen/coast.py`): next to the sea, the elevation often reads a port's apron, a
  seawall or a beach more than ten meters above its real height, and setting the sea to 0 left a cliff
  that does not exist. Where the shore is built up (streets, railways, buildings or a port within 30 m, a
  quay, a breakwater, sand, or a straight shore of 60 m or more with the city within 150 m), the
  terrain is lowered to about 2 m above the water and blends smoothly back to the original elevation 200 m
  inland. Natural coast and cliffs (more than 25 m above the sea) stay as they were. Rule
  `terrain.coast`; the summary includes `coast_lowered_m` and `coast_max_drop`.

The summary includes `"water"` with the level of each body. `--no-level-water` goes back to water laid as-is
on top of the elevation.

### Quays, water surface and boats

![Quay wall on the Thames and boats moored in Port Vell, Barcelona](docs/muelles.jpg)

**Vertical quays.** In the city, where water (at least 4 m wide) touches hard ground (streets,
buildings, squares, `man_made=quay` or `embankment`), the shore stops being a slope: the ground comes flat
up to the edge and there a stone wall drops to below the water (`mapgen/quays.py`). The height of the edge is
that of the ground 9 m inland, between 0.8 and 3 m above the water. Parks, beaches, wetlands, grass and
woods along the shore keep their natural slope, unless a `man_made=quay` runs within 4 m, and where the wall ends it slopes down to the water over 6 m (except at the
edge of the map, where the quay continues beyond). The wall is made of the material OSM records on the quay or on the wall
running next to it (`material` or `wall:material`: brick, stone, concrete, wood or steel); with no data,
of ashlar blocks, or of brick if nearly a third of the buildings are, with a dark greenish band where it gets wet, and a concrete coping. No ground or
paving extends over the water or ramps down from the top of the quay to the bed. OSM walls and retaining
walls that run within 3 m of an already drawn quay are not repeated, and no barrier is raised
inside the water; railings are kept. Nodes `QuayWalls*`; the summary includes `quays_m`, `quay_runs` and `quay_materials`.
`"quays": {"enabled": false}` turns it off.

**Water surface.** The `Water` material carries a normal map of crossed waves that repeats every
8 m, dark and with low roughness, so it reflects the sky and glints in the sun.

**Moored boats, only where OSM says so.** A separate, optional query fetches marinas
(`leisure=marina`), mooring edges (lines with `mooring=*`) and single moorings (points with
`mooring=*` or `seamark:type=mooring` buoys). In a marina the boats go bow-on against each pontoon
(`man_made=pier`) that falls inside it, on both sides; if it has no mapped pontoons, side-on along its
shore. On a mooring edge they go side-on, one after another, on the water side, and if the water is narrower
than 14 m (a canal), they are long barges. Every boat fits entirely in the water, does not overlap a quay or
another boat, and floats at its level. There are sailboats, motorboats and barges, in four hull colors. Nodes
`Boats_<forma>_<color>` (material `BoatHull`), a `boats` list in the street furniture JSON and `"boats"` in the
summary; cap `boats.max` (400). Where OSM marks no moorings, no boat appears.

### Harbor: ships, containers and cranes

![Port of Valparaíso: the satellite photo (top left) and the generated result: gantry cranes and container stacks at the terminal, Navy ships moored alongside each other by the breakwater, and a bulk carrier](docs/puerto.jpg)

Ships and containers are not in OpenStreetMap (they move), but they can be seen in the satellite photo, so
they are read from there (`mapgen/harbor.py`, rules in `docs/reglas.md`):

- **Ships:** on the sea or a dock basin, each elongated blob that is not water (10 to 400 m, much
  longer than it is wide) is a ship of that length, width and heading. Ships moored side by side are separated, and the boom of a crane
  over the water does not count as a ship. Based on its shape and color it is drawn as one of five types:
  - **container ship** (deck in bright colors): rows of containers on deck, box by box;
  - **bulk carrier** (90 m or more): hatch covers in the color seen from above and, on half of them,
    deck cranes;
  - **grey ship** (long, slim and grey from end to end, like a warship or patrol vessel): superstructure
    amidships with hangar, mast, a gun at the bow and a flight deck at the stern;
  - **general cargo** (30 to 90 m): low hatches and a cargo boom;
  - **boat** (under 30 m): cabin and mast.

  All of them have a hull with sheer (the bow higher), bulwark, the red band of the underwater hull at the
  waterline and, on merchant ships, the deckhouse at the stern in storeys with its band of windows, a bridge with wings,
  radar mast, funnel and orange lifeboats.
- **Containers:** in a container terminal (or a port), stacks of 1 to 4 forty-foot boxes, only in
  blocks, never on streets, railways or buildings, or under the crane gantries. The top box has the
  color seen in the photo; the ones below, fleet colors (red, blue, green, orange, beige, grey...).
  Each box has corrugated sides, rails, corner castings and, at one end, the doors with their four locking
  bars.
- **Gantry cranes:** one every 100 m along the waterfront edge of each container terminal:
  a four-legged gantry on wheeled bogies, a double boom over the water with its backreach, an A-frame tower
  with stays, a trolley with cab and machinery house; all in the same color per port (blue, red, white
  or orange).

**Textures.** Containers use the corrugated steel
[CorrugatedSteel005](https://ambientcg.com/view?id=CorrugatedSteel005) and ships and cranes the painted metal
[PaintedMetal012](https://ambientcg.com/view?id=PaintedMetal012), both from ambientCG under the CC0 license.
The corrugated steel is used to build a near-white container atlas (side, roof, doors and front), which each
box tints with its color; the paint is used with the wear smoothed out, like that of a ship in service. They are
downloaded the first time and stay in the cache; with no network they are generated in code. With `--textures` they are replaced
by `container_steel.jpg` and `ship_paint.jpg` (plus `_normal` and `_orm`).

Everything goes in the `Harbor` node, with two materials: `ShipPaint` (ships and cranes) and `Container`. The summary
includes `ships`, `ship_kinds`, `container_ships`, `container_stacks` and `port_cranes`. It is turned off with `"harbor": {"enabled": false}`.

## Vegetation by climate

Which trees there are, how big and how close together depends on the place. Without downloading anything, `mapgen/climate.py`
classifies the point into one of eleven classes (tropical wet, savanna, hot desert, steppe, Mediterranean,
subtropical, temperate, cold coniferous, near the tree line, high mountain, polar) using:

1. latitude and altitude (estimated mean temperature and the altitude up to which trees grow);
2. a table of the world's large dry, Mediterranean and savanna regions;
3. what is seen on site: outside the city, if almost all the natural ground is soil, sand or rock,
   the class shifts one step drier; if it is green in a dry region (an oasis, an irrigated valley), it shifts one step wetter;
4. OSM tags: `species`, `genus`, `taxon` and `leaf_type` on each tree or wood **always
   take precedence** for that tree, and if eight or more are tagged, the mix for the rest moves toward them.

Each class defines two mixes: what grows wild (woods, trees seen in the imagery outside the city)
and what is planted (streets, parks, single trees). Besides broadleaf, conifer and palm there are three
new low-poly shapes: **cypress or poplar** (narrow and tall), **acacia** (wide, flat crown, for
dry climates) and **shrub**, which also fills `natural=scrub`, `natural=heath` and
`natural=shrubbery` areas. Shrubs carry clusters of cut-out leaves over a dark fill, like the crowns.

![Flower and shrub bed along the edge of a garden, in London](docs/jardines.jpg)

**Gardens and flower beds.** Along the inner edge of each park and garden (`leisure=park`, `leisure=garden`)
go groups of shrubs, with empty stretches that vary along the edge (denser in gardens);
never on paths, streets or buildings. Flower beds (`landuse=flowerbed`) are soil with flowers of
several colors.

The summary explains the decision:

```json
"vegetation": {
  "climate": "mediterranean", "climate_name": "mediterráneo", "estimated_mean_temperature_c": 11.1,
  "why": ["latitud 43.4° N y 290 m de altura: unos 11 °C de media anual", "dentro de una región de clima mediterráneo"],
  "wild_mix": {"broadleaf": 0.46, "shrub": 0.22, "conifer": 0.2, "cypress": 0.12},
  "planted_mix": {"broadleaf": 0.5, "cypress": 0.2, "conifer": 0.15, "palm": 0.15},
  "planted": {"broadleaf": 1184, "shrub": 619, "conifer": 509, "cypress": 311}
}
```

If the classification is not convincing, `--climate` sets it by hand (`temperate`, `arid_hot`, `tropical_wet`…).

## Trees, street furniture and custom models

![Palms, broadleaf trees and conifers](docs/arboles.jpg)

**Variety: shape, tone, size and rows** (`mapgen/trees.py`). Broadleaf trees have three crown shapes:
round, oval (taller than wide) and spreading (wide and flattened); together with the cypress (columnar), the palm, the
conifer and the acacia, that makes six growth forms. The shape and the foliage tone (dark, medium, light or olive) come from the
genus in `genus`/`species` (a plane tree spreads and is light, a linden is oval, an olive tree is olive) or, if missing,
from `leaf_cycle` and the climate zone, seeded by `osm_id`. The tone changes only the vertex color:
each combination is another mesh with the same materials, shared by all its copies (nodes
`Trees_broadleaf_spreading_light_1`…). Size follows `height`; if missing, `circumference` (trunk
girth) gives the age and height, and `diameter_crown` the crown width; with no data, a seeded age within
the climate's range, with narrower crowns on young trees. Each `natural=tree_row` and each block with street
trees gets a single species, shape, tone and nearly the same age, and rows are spaced evenly according to
growth form (4 m for cypresses, 6 m for palms, 8 to 10 m for broadleaf), centered on their stretch.

**Species, age and season.** Without `species` or `genus`, the species comes from a per-climate table of what is
actually planted on sidewalks and in parks (plane trees, lindens and maples in temperate climates; chinaberries, hackberries, holm oaks and
some palms in Mediterranean ones; jacarandas, crape myrtles and camphor trees in subtropical ones; date
palms and carob trees in the desert; birches and spruces in the cold). Palms are only in the tables for
warm climates. A street gets the same species along the whole block; single OSM trees without a species that
line the same street (three or more) are treated as its row; in a park each tree has its own species and
age. Some street rows (and trees with a recent `start_date`, `height` under 4 m, or on a street
with a recent `start_date`) are newly planted trees, 2.6 to 4 m tall, with a wooden stake (node `TreeStakes`).
Deciduous trees (`leaf_cycle`, the species or genus, or the climate's proportion) change with the season
of the hemisphere: light green buds in spring, yellow, red or brown in autumn depending on the genus (material
`LeafCardsAutumn`) and leafless in winter. Conifers, palms and cypresses do not change, nor does anything in the
tropics. The date is `--fecha AAAA-MM-DD` (or `--date`); without it, the month from `--mes`; with neither, all trees have leaves (so a map does not come out different depending on the day it is generated). The
summary records it in `"vegetation": {"season": {"date", "hemisphere", "name", "foliage"}}`. Fixed along the way:
«Carpinus» is no longer mistaken for a pine, nor «Robinia pseudoacacia» for an acacia.

**Crowns that do not vanish at a distance.** Each leaf card has its back face with its own vertices, 4 mm
behind the front one. Previously they shared vertices: Godot's automatic simplification (LOD), which is generated
on import if the `.glb.import` is not there, saw a closed mesh with no volume and removed it entirely "without error",
even up close: palms were left as bare poles and crowns reduced to the polyhedral fill with the branches sticking out.
Now they look the same with or without the `.import`. The branches of broadleaf trees end inside the crown and
the fill is a smoother sphere. Tubes (trunks, branches, poles, street lamps) are built in glTF vertex
order, facing outward.

**Trunks and tree pits.** Trunk thickness follows height and species: a 9 m street tree has a
trunk of about 35 cm, a 12 m conifer about 40 cm, an 11 m palm about 45 cm, and the base barely
flares. At the foot of each tree planted in hard ground within 12 m of a street (not in grass, park, woods or
soil) goes a tree pit: a 1.2 m square of soil with a stone edge, or in three out of ten an iron
grate, aligned with the street. It shrinks so it does not touch the roadway or a building, is omitted if it does not fit (under
70 cm) or if the ground beneath it has a step, and follows the slope. Nodes `TreePits` and `TreePitGrates`
(material `TreePits`); `"street_trees": {"pit": 0}` turns them off.

![Street trees in Paris with their soil or grate tree pit](docs/alcorques.jpg)

High and ultra can use the [bundled CC0 props](docs/asset-library/README.md) from Poly Haven.
Use the Godot add-on for sector visibility ranges, including baked exports. Other readers may show both detail levels at once.
Set `"asset_library": false` in the rules to keep procedural models. Your models take priority.
Put `.glb` files in a folder and pass it with `--models`:

| File | Replaces | Expected orientation |
|---|---|---|
| `tree_broadleaf.glb`, `tree_broadleaf_2.glb`, `tree_broadleaf_3.glb` | Broadleaf trees | — |
| `tree_conifer.glb`, `tree_conifer_2.glb` | Conifers | — |
| `tree_palm.glb`, `tree_palm_2.glb` | Palms | — |
| `tree_cypress.glb`, `tree_cypress_2.glb` | Cypresses and poplars | — |
| `tree_acacia.glb`, `tree_acacia_2.glb` | Acacias and other dry-climate trees | — |
| `shrub.glb`, `shrub_2.glb`, `shrub_3.glb` | Shrubs | — |
| `lamp.glb` | Pole street lamps with an arm (street, avenue, motorway); `lamp_<estilo>.glb` replaces one style | Arm toward +X |
| `traffic_light.glb` | Traffic lights | Lights toward −X |
| `bench.glb` | Benches | Backrest toward −Z |
| `bus_shelter.glb` | Bus stops | Open toward +Z |
| `bollard.glb` | Bollards | — |
| `tree_pit.glb`, `tree_pit_grate.glb` | Tree pits (1 m per side, scaled) | Sides parallel to X and Y |

Models are Y-up, in meters, with the base at the origin. Trees are scaled to the
height of each individual tree. Static meshes support embedded PNG/JPEG PBR maps, UV sets, tangents,
alpha and emission. Factors are preserved for both shared and separate occlusion and
metallic-roughness images. Animation and skinning are unsupported.

## Offline and on a poor connection

Everything that is downloaded stays in the cache (`.mapgen-cache`, or the folder given by `--cache-dir`), so
regenerating a place does not use the network again.

- **`--offline`** does not touch the network: it uses only the cache and, if something essential is missing, says so right away.
- **Overloaded servers:** each download is retried with increasing waits and honouring what the server
  asks for. OpenStreetMap is queried on four mirrors; if the whole area does not come through, it is requested in
  quarters and merged.
- **Interrupted downloads:** an incomplete image is discarded and requested again, and a damaged file
  in the cache repairs itself.
- **Optional data does not break generation.** Without elevation, the terrain comes out flat; without satellite imagery, the
  ground comes from OpenStreetMap; without photos or without the footprint catalog, the model comes out anyway. Each case
  is noted in `notes` in the `.json`. Only OpenStreetMap is essential.
- The `.json` includes in `network` how much came from the cache, how much was downloaded, the retries and the failures.

## Lightweight files

The `.glb` stores each piece of data in the smallest format that does not change what you see:

- duplicate vertices are merged;
- vertex color goes in one byte per channel, UVs in 16 bits when they fit between 0 and 1, and
  indices in 16 bits in meshes with fewer than 65,536 vertices;
- copies of trees and street furniture (merged or with `--instancing`) are split into groups of at most 150 m
  (under a node with the usual name, `Trees_broadleaf_1/Trees_broadleaf_1_00`…): the
  engine stops drawing the groups that fall outside the view;
- small things carry in their `extras` a draw distance (`mapgen_range`) and whether they cast a shadow
  (`mapgen_shadow`): grass 80 m, tree pits 120 m, bollards 150 m, trash bins and bike racks 180 m,
  pedestrians 160 m, benches 220 m, parked cars 450 m, boats 700 m; grass, tree pits and bollards without shadow. With the
  Godot plugin these become `visibility_range_end` and `cast_shadow` on import;
- where there is forest, the most repeated models are simplified until all copies add up to
  about `--copy-triangles` triangles (500,000). Each model keeps at least a quarter of its
  triangles, and edges and seams are not touched. `--copy-triangles 0` disables it.

Only core glTF 2.0 formats are used. Positions and normals stay at 32 bits: reducing them
requires the `KHR_mesh_quantization` extension, and Godot 4.5 refuses to open files that require it.

Measured with `--no-photos` (before → now):

| Place | Radius | Before | Now |
|---|---|---|---|
| Tuscany, countryside with forest | 300 m | 80,6 MB | 35,5 MB |
| Rural Chiloé | 300 m | 62,7 MB | 30,6 MB |
| Sydney, coast | 300 m | 19,4 MB | 15,7 MB |
| Santiago downtown | 200 m | 14,5 MB | 12,0 MB |

In a city, more than half of what remains is textures (7 to 10 MB: some 35 to 45 images of
1024 px). `--texture-size 512` brings them down to about a quarter. For forests, the lightest option is still
`--instancing` with the Godot plugin.

### Performance in Godot

Measured in Paris (Pont Neuf, 300 m radius, Forward+), with the plugin enabled:

| View | Before: draw calls / triangles / shadow draws | Now |
|---|---|---|
| Street level | 153 / 613.000 / 617 | 279 / 302.000 / 972 |
| From above | 200 / 407.000 / — | 389 / 306.000 / 478 |

At street level half as many triangles are drawn: distant groups of trees and street furniture fall
outside the view or beyond their draw distance. There are more draw calls (the groups are smaller),
but each one is light. Without the plugin the map looks the same; the distances just are not culled.

**Occluders.** Each building 5 m or taller and 40 m² or larger contributes a simple box, inset 40 cm inside its
walls and running from the ground to the eaves, to the `BuildingOccluders-occonly` node. Godot imports it as an `OccluderInstance3D`
(so does the tile loader), and with *Project → Project Settings → Rendering → Occlusion Culling →
Use Occlusion Culling* enabled it stops drawing what is behind a block: at street level, almost
all the rest of the city. It is turned off with the `occluders.enabled` rule.

## Large maps in tiles

A map several kilometres across in a single `.glb` forces the engine to load and draw all of it. With
`--tiles` it is written in parts:

```bash
mapgen generate --radius 2000 --tiles 250 -o output/ciudad.glb -- -33.4376 -70.6512
```

Instead of `output/ciudad.glb` you get the folder `output/ciudad/`:

- `tile_X_Y.glb`: a full tile, with its collisions (`-col`), trees, street furniture and lights. The
  nodes are named the same as in the single-file map.
- `tile_X_Y_lod.glb`: the same tile for viewing from afar: ground, water, streets, sidewalks, bridges and
  buildings, without collisions, trees or street furniture (about half the triangles in a city).
  The ground is identical to the full version's, so no cracks open between one and the other.
- `textures/`: the textures, a single copy for all tiles.
- `tiles.json`: the index. Each tile lists its `x`, `y` indices, its files, its box (`min`, `max`,
  in Godot axes), triangles and size.

Tiles follow a fixed grid anchored at the chosen point: tile (x, y) covers from x·side to
(x+1)·side to the east and from y·side to (y+1)·side to the north, with indices that can be negative
(`tile_m1_0.glb` is (−1, 0)). It is best for the radius to be a multiple of the side, so the tiles
on the edge are complete. All of them come in place: they load without being moved. The metadata `.json`
(`output/ciudad.json`) is written as always.

Measured in Santiago downtown with a 1000 m radius and 250 m tiles: 64 tiles, 76 MB for the full ones,
38 MB for the light ones and 9 MB of shared textures.

### In Godot

Copy the folder into the project (Godot imports each tile and reuses the textures), add a
`Node3D` with the script `addons/mapgen/mapgen_streamer.gd`, set `tiles.json` in `manifest` and the
player or camera in `target`:

| Property | Purpose | Default |
|---|---|---|
| `near_distance` | Up to this distance tiles are loaded in full | 300 m |
| `far_distance` | Up to this distance the light version is shown (0 = do not use it) | 1500 m |
| `margin` | Margin before dropping a level or unloading, so tiles do not pop in and out at the boundary | 50 m |
| `max_loading` | How many tiles load at once | 2 |
| `verbose` | Print each load and unload to the console | no |

Tiles load in the background and the previous version stays visible until the new one is
ready. The signals `tile_loaded(id, level, node)` and `tile_unloaded(id, level)` report each change (for
example, to hook up the traffic lights or lights of a tile that just arrived). The script can also read
a folder outside the project (`user://` or a path on disk): there it opens the `.glb` files directly,
creates the collisions itself and shares the textures between tiles. When exporting the game, add
`*.json` to the filters for non-resource files so that `tiles.json` is included.

Collisions only exist in the full tiles: anything that must collide with the ground has to be
within `near_distance` of the `target` node.

### Extending a map toward the cardinal directions

A map generated with `--tiles` can be extended later, without regenerating what is already there:

```bash
mapgen generate --radius 500 --tiles 250 -o output/ciudad.glb -- -33.4376 -70.6512
mapgen extend output/ciudad --norte 500 --este 250
```

| Option | Purpose |
|---|---|
| `--norte`, `--sur`, `--este`, `--oeste` METROS | How much is added toward each side (north, south, east, west). Rounded up to the next multiple of the tile side |
| `--cache-dir`, `--offline` | As in `generate` |
| `--mapillary-token` | Only if the original map used it (here too, it is not written to any file) |

Each new strip spans the full width the map has at that moment, so the map stays
a rectangle. Everything else (rules, country, climate, resolution, options) is taken from the original map: it is
stored in `output/ciudad/_estado/`, which does not need to be copied into the game. A map can be extended as many times
as you like, and if an extension is interrupted, running the command again finishes it.

What changes in the folder:

- `tile_X_Y.glb` and `tile_X_Y_lod.glb` are added on the same grid, and their rows at the end of
  `tiles.json`. Tiles that were already there are not touched: neither the files nor their rows.
- For each new area there is an `ampliacion_NNN.json` (metadata) and an `ampliacion_NNN_grafo.json` (street
  graph). Their coordinates are local to the area; to convert them to map coordinates, add the `offset`
  found under the `corridor` key in the same file, just as in corridor mode.

How the new part fits the old:

- **Terrain**: at the edge, the new part takes exactly the heights the map already had and gradually
  blends, over about 100 m, into the freshly downloaded relief. No step or crack is left.
- **Streets, sidewalks and ground** are cut exactly at the edge and continue on the other side with the same width and at
  the same height.
- **Buildings**: one that the original map left cut at its edge is completed on the other side with the
  missing part, at the same height; those that fall entirely in the new area come out whole.
- **Trees, poles and signs** are placed only in the new area, without repeating those already there.

Measured in Santiago downtown: a 500 × 500 m map with 250 m tiles, extended 250 m north and
250 m east (5 new tiles, 294 buildings, 12 MB), takes 17 s with the data already downloaded. At
the seams the terrain matches exactly and streets and sidewalks differ by at most 3 cm in height.

![Map extended to the north and east, and a street that crosses the seam](docs/ampliar.jpg)

Limitations: it only works for tiled maps (`--tiles`) generated since version 1.0, which are the ones that
store `_estado/`; a single-`.glb` map has to be generated again. The water level is calculated
per area, so a river that crosses the seam may change level by a few centimetres there. And a street
intersection that was a few meters outside the original map did not exist for it: its pavement markings
start on the new side.
## Corridor mode: just a strip along a line

A metro or train simulator doesn't need the whole city, only what you can see from the track.
`mapgen corridor` generates the map only in a strip around a line (the route), in sections:

```bash
mapgen corridor --path docs/ejemplos/linea5.geojson --corridor-width 200 --chunk-along 400 --no-rails -o output/linea5
```

The route is a GeoJSON with a `LineString` or `MultiLineString` (lon, lat coordinates, as the format
requires; it can be inside a `Feature` or `FeatureCollection`), or a list of `lat,lon` points in
a `.json` (`[[lat, lon], …]`) or a `.csv` (one `lat,lon` row per point). It accepts all the options of
`generate` (ground, climate, lights, rules…) plus:

| Option | What it's for | Default |
|---|---|---|
| `--path FILE` | The route | required |
| `--corridor-width METERS` | Width of the strip **on each side** of the line | 200 |
| `--chunk-along METERS` | Length of each section along the line | 400 |
| `--origin LAT,LON` | Shared geographic origin for all sections. Use the same one for all your lines so they fit together | the first point of the line |
| `--skip FROM-TO[,…]` | Sections that are not generated, as distances in meters along the line (`1200-1850,4000-4600`): the tunnels | none |
| `--skip-area FILE` | GeoJSON with polygons that are not generated either | none |
| `--anchos FROM-TO:WIDTH[,…]` | A different width per side in those sections (`1200-1850:350`); narrower works too. The change is gradual | none |
| `--ancho-viaducto METERS` | Width per side where the line runs next to a track on a bridge or with `layer` above zero in OSM (stretches of 60 m or more): from up high you can see farther. The sections are listed in `corredor.json` (`elevated_m`) | 0 (same as the rest) |
| `--restart` | Redo all sections even if the folder already has the ones from an identical run | no |
| `--no-rails` | No tracks, platforms or viaducts (their strip is left empty, so you can place your own) | with tracks |
| `--lejania KM` | Real terrain around the strip up to this distance, for the horizon (0 turns it off) | 60 |
| `--edificios-lejanos KM` | Buildings of 40 m or more up to this distance from the strip, without detail (0 turns them off) | 3 |
| `--no-tiles-lod` | Don't write the lightweight version of each section | with it |

With a `MultiLineString` each line is split separately and the distances keep adding up from one line
to the next. Draw a single centerline per track: two parallel lines a few meters apart (one per direction)
split the strip into slivers.

### What gets written

The `output/linea5/` folder ends up with:

- `parte_000.glb`, `parte_001.glb`…: one section each, with the usual nodes (`-col` for
  collisions, trees, street furniture, lights).
- `parte_000_lod.glb`…: the lightweight version of each section for viewing from afar (ground, water, streets and
  buildings), as with `--tiles`.
- `parte_000.json` and `parte_000_grafo.json`: the metadata for each section (streets, graph, trees,
  street furniture, places, landmarks), the same as for a standalone map and in the same coordinates as its `.glb`.
- `textures/`: the textures, a single copy for all sections.
- `lejania.glb`: what is seen beyond the strip, in the coordinates of the shared origin (`offset` 0):
  the real terrain up to `--lejania` km in a coarse mesh (the hills and the mountain range that close off the
  horizon), colored by height and slope, with snow above the snow line for that latitude and the
  drop from the Earth's curvature (about 250 m at 60 km); and buildings of 40 m or more up to
  `--edificios-lejanos` km from the strip, as prisms without detail, so the city skyline is recognizable
  (lit material with the usual fog, a muted gray that changes with the orientation of each wall,
  roof in the color of the photo and haze with distance, the same as the urban relief).
  It has a hole where the strip is. With satellite imagery (the usual one, `--imagery-url`), the terrain
  is draped with it: about 35 m per pixel in the far distance and about 5 m in the `--edificios-lejanos` km around
  the line, with a finer mesh there; from afar the city looks like a city (roofs, streets, parks)
  and not like a single-colored plain, and the mountain range shows whatever snow the image has. The index lists it under
  `backdrop`, with the image attribution. It is only rebuilt if the strip changes. In Godot,
  `mapgen_environment.gd` takes the haze from the sections (see *Sky and haze*): the mountain range is tinted
  by it and blends into the horizon; without that data, raise its `visibility` to 40–80 km.
  **Urban relief.** So that the distant city isn't a flat band, around the strip (without entering
  it or its margin) there is a grid of 100 m cells up to `--edificios-lejanos` km and of 200 m cells about 4 km
  beyond that, one mesh per ring (`SkylineNear`, `SkylineFar`), without texture. The height of each cell is a
  percentile of the OSM buildings that fall in it (lightweight query: only the center and tags of those that
  have `height` or 3 or more floors; nearby it is capped at 40 m because the towers are already there as prisms); where OSM
  gives no heights, the urban `landuse` provides one (residential about 7 m, commercial about 13 m…) and, with no
  OSM data, the satellite image (little vegetation and high contrast) gives a low height. Each cell has one to
  three blocks in its quarters (two far away), set back from the edge to leave streets, with stepped heights
  around the cell's height and an occasional one that sticks out; it all comes from a per-cell seed, always the same. A
  block rests on the lowest of its corners and is left out if the ground under it is sloped (a hill). The
  roofs take the color of the photo and the walls a gray that changes with orientation, all fading into
  the haze with distance; in the far ring, anything of one or two floors is left out (it would be hidden). Without network or
  cache, it degrades gracefully: only what the image says, or nothing. The index reports in `backdrop.skyline` how many
  cells came from each source.
- `corredor.json`: the index.

**Coordinates.** Each `.glb` is in meters around the center of its own section, not the shared
origin: that way the numbers stay small even if the line is 30 km long, and the engine doesn't lose precision
far from the origin. The index gives, per section, the exact displacement `offset` (in Godot axes: X east,
Y up, −Z north) relative to the shared origin. **Placing each piece at its `offset`, they all fit together.**
The heights of all sections are measured from the same zero: the terrain at the shared origin.

```json
{
  "format": "mapgen-corridor",
  "origin": {"lat": -33.5176626, "lon": -70.6013241, "elevation_m": 600.3},
  "width_m": 200.0, "chunk_along_m": 400.0, "length_m": 2500.0,
  "textures": "textures",
  "pieces": [
    {
      "id": "parte_000", "file": "parte_000.glb", "lod": "parte_000_lod.glb",
      "metadata": "parte_000.json", "graph": "parte_000_grafo.json",
      "line": 0, "from_m": 0.0, "to_m": 400.0,
      "origin": {"lat": -33.51651276, "lon": -70.60201369},
      "offset": [-64.0, 0.0, -128.0],
      "min": [-388.57, -7.69, -453.19], "max": [199.88, 71.1, 199.88],
      "triangles": 117129, "bytes": 4605140, "lod_triangles": 58963, "lod_bytes": 2508024
    }
  ]
}
```

`origin` is the latitude and longitude of the section's center (the 0,0,0 point of its `.glb`); `min` and `max`, its
bounding box already in shared-origin coordinates; `from_m` and `to_m`, the stretch of line it covers.

### How the sections fit together

- **Split without overlaps.** Each section gets the part of the strip that is closest to its stretch
  of centerline: the boundary between two sections is a cut perpendicular to the line exactly where the section changes.
- **Ground, water, streets and sidewalks are cut exactly at that boundary** (the triangle that crosses it is split),
  and each section's terrain is stitched to its neighbors': no gaps or steps are left. All sections
  use the same terrain grid and repeating textures follow the pattern of the shared origin, so
  the pattern of the grass or a sidewalk doesn't jump at the cut either.
- **Buildings, trees and street furniture go whole into a single section:** the one that contains their center. A building
  that crosses the edge of the strip is included complete, not cut. The terrain reaches the edge with its
  natural slope, without a wall or skirt.
- **Country, driving side and climate** are decided in the first section and apply to the whole line.

Each section downloads only its own data (reusing the cache), so a 10 to 30 km line doesn't need to
download or hold everything in memory at once. If the run is interrupted (the network, a power outage),
just repeat the same command: the sections already written are kept and it continues from where it left off.

### In the web interface and in Godot

In `mapgen serve`, the **Corredor** section loads the route, draws the strip with its sections on the
map (they update when you change the width, the length or the excluded sections) and generates; the 3D view shows the
assembled line.

In Godot, the plugin panel also generates corridors (see [Godot plugin](#godot-plugin)), and the same `addons/mapgen/mapgen_streamer.gd` used for tiled maps reads `corredor.json`:
set it in `manifest` and it loads, unloads and places each section in its spot based on the distance to `target`.
To assemble it by hand, instance each `parte_NNN.glb` and set its `position` to the `offset` from the index.

### Measured

Santiago Metro Line 5, 2.5 km of the Av. Vicuña Mackenna viaduct from the tunnel mouth next to
Bellavista de La Florida heading north, past Mirador and Pedrero (`docs/ejemplos/linea5.geojson`,
OpenStreetMap geometry), with `--no-rails`, 200 m per side and 400 m sections:

- 7 sections, 1.12 km² of strip, 1,184 buildings, 730,000 triangles.
- **47.8 MB in total:** 27.0 MB the full sections, 11.8 MB their lightweight versions, 7.5 MB of shared
  textures and 1.5 MB of metadata and graphs.
- **Time:** about 7 to 10 s per section with the data already in the cache (about a minute for the whole line).
  The first time, the OpenStreetMap download dominates: in the test, with the public servers overloaded,
  the full run took 6 min 53 s (a single section waited 3.5 min for them to respond).
- **Fit at the 6 cuts** (vertices that coincide in plan view between neighboring sections): terrain 0.00 cm,
  roadways up to 0.13 cm, ground patches up to 0.3 cm and sidewalks up to 4.7 cm at isolated points of the
  curb (the curb is built in stretches and its top edge can differ by those centimeters).
- Imported and assembled in Godot 4.5 with each section's `offset`: no visible gaps or steps
  from the height of the viaduct (12 m above the street) or from above.

![Line 5 corridor in Godot](docs/corredor.jpg)

### Ride from the train window

With the corridor already generated, `mapgen recorrido <carpeta>` follows one of the tracks along the rails of the
sections (end to end, or from `--desde parte_010` to `--hasta parte_020`; if `--hasta` comes first, in reverse)
and writes `recorrido.json`: a smoothed line every 2 m at rail height. `--otra-via` takes the
opposite track. In Godot, a `Camera3D` with `addons/mapgen/mapgen_ride.gd` (file in `ride`, speed in
`speed_kmh`) travels along it 2.2 m above the rail, looking 60 m ahead, while
`mapgen_streamer.gd` loads the sections. With `--vistas METERS` it also writes `recorrido.views`, one view
every so many meters, for rendering a video frame by frame.

### The above-ground lines of the Santiago Metro

`docs/ejemplos/` includes the complete lines 2, 4, 4A and 5 (`metro_l2.geojson`, `metro_l4.geojson`,
`metro_l4a.geojson`, `metro_l5.geojson`, OpenStreetMap geometry). Each file stores in
`properties.skip` the underground sections, measured along the line and leaving 150 m of the tunnel
mouth in view. With the same `--origin` the four strips fit together:

```bash
for l in l2 l4 l4a l5; do
  skip=$(python -c "import json;print(json.load(open('docs/ejemplos/metro_$l.geojson'))['properties']['skip'])")
  mapgen corridor --path docs/ejemplos/metro_$l.geojson --corridor-width 250 --chunk-along 400 \
    --skip "$skip" --origin=-33.50,-70.63 --rules docs/ejemplos/santiago_etiquetas.json -o output/metro_$l
done
```

| Line | Length | Above ground | 400 m sections |
|---|---|---|---|
| 2 | 24.6 km | 4.9 km | 12 |
| 4 | 23.9 km | 13.6 km | 34 |
| 4A | 8.3 km | 8.2 km | 21 |
| 5 | 29.1 km | 11.8 km | 33 |

`santiago_etiquetas.json` adds what OSM doesn't yet say about those places (the brick of the Inacap campus,
see [`tags` rule](#facade-color-from-photos)). With 250 m per side, the buildings visible from the train are included: the USM San Joaquín campus and the
Inacap campus on Camino Agrícola (about 110–130 m from L5), the Florida Center and Mall Plaza Vespucio
(next to Bellavista de La Florida). Whatever is farther away goes in standalone maps with `mapgen generate`,
for example the Estadio Monumental (`--radius 300 -- -33.5065 -70.6060`, 540 m from L5) and the Templo
Votivo de Maipú (`--radius 350 -- -33.5108 -70.7655`, above the underground part of L5). The first
run is dominated by the OpenStreetMap download: with the public servers overloaded each section can
take several minutes; if a run is cut off, repeating the same command continues from the last finished section.

## Godot plugin

[`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) is a plugin for Godot 4.5: copy the folder
to `addons/mapgen` in your project and enable it in *Project → Project Settings → Plugins*. It uses the
executable in `addons/mapgen/bin/` if present (that is how it ships in the Windows and Linux packages); otherwise,
the system Python with mapgen installed.

It adds the **Mapgen** panel to the editor:

1. Enter latitude, longitude and radius (or paste "latitude, longitude" copied from a map).
2. **Generar mapa** calls mapgen, shows the progress and puts the `.glb` in `res://maps`.
3. **Añadir a la escena** adds the map to the open scene and, where relevant, attaches the
   `MapgenNight` (day and night) and `MapgenTraffic` (working traffic lights) nodes, already connected.

Under *Qué generar* you can also choose **a corridor along a line**: give the route
(GeoJSON or a list of lat,lon points) and the width on each side. The panel calls `mapgen corridor`, puts the
sections in a folder inside `res://maps`, and *Añadir a la escena* adds a `mapgen_streamer.gd` with
its `corredor.json` already set (you only need to pick the player or the camera in `target`).

The panel offers the ground type, night lights and their color, copies as MultiMesh, street photos and
offline mode. The *Programa* field accepts the path to the mapgen executable or the Python command. The Mapillary token is not asked for in the panel: it is taken from the environment variable, as on the
command line.

The plugin also includes:

- `gpu_instancing.gd`: makes Godot read the trees and street furniture from `--instancing` as `MultiMeshInstance3D`,
  and draws the `Ground_*_soft` materials before the contact shadows that go on top of them.
- `view_ranges.gd`: on import, gives grass, tree pits and street furniture their draw distance and turns off
  shadows where they add nothing (see [Performance in Godot](#performance-in-godot)).
- `mapgen_night.gd` and `mapgen_traffic.gd`: the night and traffic light scripts. As children of the map
  they need no configuration; elsewhere, assign them the map in `map`.
- `mapgen_environment.gd`: sun with shadows, sky, distance fog and occlusion, based on the time of day.
  See [Recommended environment](#recommended-environment).
- `mapgen_streamer.gd`: loads and unloads the tiles of a map made with `--tiles` around the player.
- `mapgen_navigation.gd` (`MapgenNavigation`): a `NavigationRegion3D` that, as a child of the map, bakes
  the navigation mesh in a thread from what has collision (terrain, sidewalks, streets, bridges, buildings and the
  boxes of objects) within `radius` meters around `center`, or around the `follow` node (the player), and
  rebakes it when that node moves `rebake_distance` away. By default it is set up for a person; for cars,
  radius 1.2 m and `only_paved` (only streets and sidewalks). Agents use it with `NavigationAgent3D`.
- `generator.gd`: for calling mapgen from your own code (`run(opciones)` returns the summary).
- `mapgen_data.gd`: reads the `.json` and the street graph, and answers the nearest node, the shortest
  route and places by category. See [Game data](#game-data-street-graph-places-and-addresses).

## In Godot 4

1. Copy the `.glb` together with its `.glb.import` (and the `.json` if you'll use it) into your project. Godot imports it automatically.
2. Drag the `.glb` into a scene.

Details of how the model comes:

- **Axes and scale:** X is east, Y is up, −Z is north. 1 unit is 1 meter. The point you chose
  is at the origin, with the ground at Y = 0.
- **Collisions:** `Terrain_*`, `Buildings_*`, `Roads`, `Sidewalks` and the other walkable surfaces (`ColoredLanes`, `Medians`, `Ballast`, `TramBed`, `Platforms`, `Bridges`, `RailBridges`, `Barriers`, `TunnelPortals`) have the `-col` suffix, with which
  Godot creates a `StaticBody3D` with exact collision on import.
  Repeated objects collide as a simple box, all in one `PropColliders-colonly` node, which Godot turns into
  a static body with no visible mesh. Trees collide with the trunk up to 3 m (not the crown). Street lamps
  and traffic lights collide with the pole. Benches, trash cans, mailboxes, drinking fountains, bike racks, bollards, bus stops,
  parked cars and boats collide with their model's box. Grass, shrubs and moldings don't collide.
- **Nodes:** `Terrain_x_y`, `Ground_x_y` (patches of other ground types) and `Buildings_x_y` (one per tile), `Roads`, `Sidewalks`, `Markings`, `Paths`,
  `ColoredLanes` (colored bike lanes and bus lanes), `Medians`, `Bridges`, `Barriers`, `Water`, `Trees_<especie>_<variante>`, `Lamps`, `TrafficLights`, `Benches`, `BusShelters`, `Bollards` and `Signs`.
  Railways go in `Ballast`, `Sleepers`, `RailSteel`, `TramBed`, `Platforms`, `PlatformEdges` and `RailBridges`.
- **Trees and street furniture:** by default they come as meshes with all copies already placed, because Godot
  doesn't read the `EXT_mesh_gpu_instancing` extension (it leaves a single copy at the origin). With `--instancing`
  the file is smaller and each group is a single repeated model; for Godot to understand it, copy
  [`docs/godot/addons/mapgen`](docs/godot/addons/mapgen) to `addons/` in your project and enable it in
  *Project → Project Settings → Plugins* before importing: each group arrives as a `MultiMeshInstance3D`.
  Import with the editor open; headless import (`--headless`) doesn't save the positions.
  Copies that follow the slope (cars, bike racks) carry their tilt in each copy's rotation,
  and the plugin respects it.
- **Tested in Godot 4.5:** import without errors, collisions, lights, emissive materials, the two
  example scripts and the plugin.
- **Materials:** `Ground_<suelo>` (`Ground_Grass`, `Ground_Paved`…), `RoadsUnpaved`, `Concrete`, `Facade_*`, `Roof_Tiles`, `Roof_Metal`, `Roof_Slate`, `Roof_Flat`, `Roof_Membrane`, `Roof_Cool`, `Roof_Pavers`, `Roof_Green`, `Roads`, `Sidewalks`, `Markings`, `Water`,
  `Leaves`, `Bark` and `Props`. The color of each building, tree and piece of furniture is in the vertex color.
- **The `.glb.import` that comes alongside:** on import, Godot simplifies each mesh for viewing from afar (LOD).
  With tree crowns and grass, made of alpha-cut cards, that simplification erases them: at 150 m the palm trees
  become sticks. It also ignores vertex opacity and breaks the fade between grounds. mapgen puts a `.glb.import`
  next to each `.glb` that turns off LOD only on foliage (`Trees_*`, `Grass_*`…) and `Ground_*`; buildings, terrain and streets keep it. If the `.import` already exists (Godot writes it on
  import), it is only filled in when it has no per-mesh settings, and it is left alone if you already changed them. If
  you copied the `.glb` without it, in the *Import* tab set *Generate LODs* to *Disable* for those meshes.
- **Large textures:** for large maps, in the `.glb`'s *Import* tab it's best to leave the textures
  as *VRAM Compressed*.

### Recommended environment

![The same map freshly imported (left) and with mapgen_environment.gd (right)](docs/ambiente.jpg)

A `.glb` only carries geometry, materials and point lights: the sun, shadows, sky and fog
belong to the scene. That's why a freshly imported map looks flat. To make it look like the screenshots,
add a `Node3D` with the [`mapgen_environment.gd`](docs/godot/addons/mapgen/mapgen_environment.gd) script.
It needs no configuration: it creates its own sun and its own `WorldEnvironment`.

| Property | What it does | Default |
|---|---|---|
| `hour` | Solar time (0 to 24). The sun, the sky color and the fog follow it; at night a faint moonlight remains | 10.5 |
| `latitude`, `declination` | Latitude of the map and time of year: they decide the sun's path and how high it gets | −33 and 0 (equinox) |
| `sun_energy` | Sun energy at noon | 1.0 |
| `shadow_distance` | How far shadows reach; shorter means sharper up close | 350 m |
| `visibility` | Distance at which the fog hides almost everything; 0 turns it off (if the map has its own haze, the map's takes precedence) | 6000 m |
| `map_atmosphere` | Use the sky and haze that mapgen calculated for the map (`MapgenAtmosphere` node) | yes |
| `atmosphere_json` | Map `.json` to read them from (for tiled maps, or if the node isn't in the scene) | empty |
| `clouds`, `cloud_coverage` | Clouds in the sky, and how many if the map doesn't say | yes, 0.3 |
| `ambient_occlusion` | SSAO: the fine detail of corners and joins (the large-scale part is already baked into the map) | yes |
| `far_desaturation` | Distant things lose color with distance (how much and from where, according to the map's `aerial`) | yes |
| `glow` | Glow of windows, street lamps and traffic lights | yes |

**Sky and haze.** Each map comes with its own (in the `.json`, `atmosphere`, and in an empty
`MapgenAtmosphere` node in the `.glb`, which Godot imports with the data as `extras` metadata and the web viewer as
`userData`), calculated without downloading anything beyond a coarse 30 km terrain around it
([`mapgen/atmosphere.py`](mapgen/atmosphere.py)). **Clouds:** coverage and type (cumulus, stratus or cirrus)
based on the vegetation climate and the season: Mediterranean and temperate climates get rain in winter, savanna and
tropics in summer; `--mes` chooses the month (it also sets the sun's height), without it the yearly average
is used. **Haze:** the clean-air visibility of that climate drops with dust in dry climates,
humidity near the sea, the size of the city (how much is built and how tall) and valleys enclosed by
hills, where the air stagnates under the temperature inversion (more in winter and if there's a city), and rises with
altitude; the color ranges from bluish (clean air) to whitish (humid), ochre (dust) or grayish brown (smog).
In Godot it is a depth fog with a cap: up close it builds up like the real thing and far away it doesn't hide everything, so the
distance (hills, mountain range) is tinted and blends into the horizon, which the sky paints the same color.
The clouds are a sky shader with noise (no textures). Same place and options, same sky. Everything is
in the rules (`atmosphere`: cloudiness, cloud type and visibility per climate, how much city, valley, sea
and altitude weigh) and it is turned off with `--sin-nubes`, `--sin-bruma` or, in Godot, with `clouds` and `map_atmosphere`.
The web viewer (`?atmo=0` turns it off) uses the same data.

**Aerial perspective.** Alongside the sky comes `atmosphere.aerial` ([`mapgen/aerial.py`](mapgen/aerial.py)): the
fog density (from the local haze, which already accounts for the size and density of the city, the valley, the
sea and the altitude above sea level), the humidity (the climate's, blended with what is typical for the latitude: humid tropics,
the dry belt at 20–30°, humid mid-latitudes), the color (that of the sky near the horizon: bluish with
clean air, the color of the haze with murky air), the top of the mixing layer (higher with dry heat and
a city, squashed in enclosed valleys in winter), a low fog that fills the lowlands below the map with humid
air, how much the fog takes on the sky's color and how much color distant things lose. `mapgen_environment.gd`
applies it in its `WorldEnvironment` (depth fog, aerial perspective, sun scattering, height
fog) and with a screen-space veil that fades distant things by depth (`far_desaturation`). The far distance
of corridors (`lejania.glb`: terrain, mountain range, satellite photo, distant city and towers) has the
blue of the air baked in (Rayleigh scattering): with distance it gets lighter, bluer and loses color, and the peaks
that rise above the mixing layer look sharper than the valley. Everything can be adjusted or turned off in the rules
(`aerial`: `density_scale`, `latitude_weight`, `layer_top_m`, `ground_fog`, `far_desaturation`,
`rayleigh_per_m`, `bake` to also bake part of the haze if the engine doesn't add fog, `enabled`).

Shadows, sky, fog and glow work in all three Godot renderers. Ambient
occlusion only exists in *Forward+*; in *Mobile* and *Compatibility* Godot ignores it with a warning.
Godot uses only one environment at a time: if your scene already has a `WorldEnvironment` or a sun, remove them or don't
use this script. With `mapgen_night.gd`, turn off its `night_environment` and handle night with `hour`.
Tested in Godot 4.5 with *Compatibility* and *Forward+* (without a graphics card); *Mobile* was not tested.

## Power lines

![High-voltage towers, a wooden pole, a substation, wind turbines, a pole with a transformer and service drop, and a complete scene](docs/tendido.jpg)

Each support is built from the tags of its line and its node, in any country:

- **Voltage.** `voltage` decides the class (distribution, subtransmission, high, extra high), and with it the
  tower height, the length of the insulator strings and how many subconductors each phase has. The node's `height`
  overrides the height.
- **Design.** The node's `design` or `structure`, if present. Otherwise it is inferred: barrel or *Donau* (depending on the country)
  with two circuits, delta or flat with one, tubular monopole where that's common, H-frame or pole for
  medium and low voltage. Poles are wood or concrete depending on the country, or whatever `material` says.
- **Cables.** Three phases per circuit (`circuits` or `cables`), bundled at extra high voltage, hanging in a
  catenary; a shield wire on the tops of high-voltage towers. At corners and at the end of the line
  the towers are anchor towers, with horizontal insulators.
- **Neighborhood.** Corner and end-of-line poles have a guy wire; some with houses around them carry a
  transformer, and from them run service drops to nearby houses.
- **Neighborhood overhead wiring.** Since OSM almost never maps the poles on each block, where the
  distribution network is overhead they are placed automatically (`mapgen/overhead.py`, rule `overhead_lines`): a row of poles along
  the sidewalk with the most houses on each residential or tertiary street, every ~35 m, away from corners, vehicle
  driveways, bus stops and tree trunks, with catenary cables between neighbors (and from one street to the other at
  intersections), service drops, occasional transformers, guy wires at the ends and, lower down, the
  telecom cables with the occasional splice box. If a street lamp was already on that stretch of sidewalk, the pole
  takes its place and the lamp is mounted on it. It is overhead where OSM has distribution poles or lines
  nearby; never where there are pedestrian streets or underground distribution cables, nor (except for those poles) in
  countries with buried urban networks; otherwise, where the neighborhood is low-rise and sparse. `"enabled": false` turns it off
  and `true` forces it. The poles are copies of a model and the cables are in one mesh per tile
  (`PowerLines_Cables_<x>_<y>`); the `.json` counts `street_poles`, `street_lamps_on_poles` and
  `power_telecom_spans`, separately from the OSM supports.
- **Facilities.** Substations with fence, gravel, gantries and transformers; wind turbines with their hub
  and rotor from OSM; overhead gas, oil or water pipelines on supports; and cable drops where the
  line goes underground.
- **Night and performance.** Red beacons on anything over 45 m. Identical towers are written as copies
  of a single model, and only collide with their base.

The exact numbers are in [`docs/reglas.md`](docs/reglas.md#tendido-eléctrico-mapgenpowerpy). The `.json`
statistics count supports by design (`power_designs`), cables, transformers, guy wires, service drops,
beacons, substations, wind turbines and pipelines.

## Bridges and barriers

![Multi-level highway interchange](docs/puentes.jpg)

![Bridge over a river, with its street lamps and benches on the deck](docs/puente_rio.jpg)

A way with `bridge=*` doesn't rest on the terrain. Its ends are at ground level and between them
the deck runs straight, so it crosses ravines and deep river channels without dipping. If another
street or a railway passes underneath, it rises 5.5 m per level (`layer`); over water, at least 2 m. The rise is
made with 7 % ramps: when the street leading onto the bridge has no intersections nearby, the ramp starts on
it, as an embankment: earth with grass (1:1.5 slope) where there's room on the sides and the ramp doesn't exceed
4 m in height (`RampEmbankments` node), and between walls where a building, another street or water leaves no
room; whatever is left is handled within the bridge. Each bridge has
railings, piers where it is high and its road markings. In the `.json`, ways on bridges come with
`"bridge": true` and the real height of each point. Ways in tunnels (`tunnel=yes`) are not drawn, but
their mouth is (see below).

Over water the deck is never flush, and the street lamps or benches that OpenStreetMap maps on a
bridge rest on it. The footprint catalog that fills in missing buildings often mistakes
boats and bridges for buildings: anything that falls on water or is crossed by a way is discarded.

Fences, walls, retaining walls, hedges and road barriers (`barrier=*`) are raised following
the terrain, with the height from the `height` tag or a typical one. Fences use an alpha-cut texture.

**Front yards, house fences and party walls.** In neighborhoods of low houses (`building=house`,
`detached`, `semidetached_house`, `terrace`, `bungalow`, or one- or two-story housing) the strip between
the sidewalk and the set-back facade becomes a front yard: grass with some shrubs, gravel or
pavers (more grass in humid climates, less in dry ones), with the driveway and the path to the
door paved. At the edge of the sidewalk goes the enclosure, chosen with a per-house seed according to the
region and climate: a bar fence with pillars, a low wall with a fence on top, a solid wall, a wooden
fence, a hedge or, where open front yards are customary (North America, parts of Oceania), nothing. It has a
pedestrian gate in front of the house and a vehicle gate where OSM maps an access (`highway=service`), where
there's a garage on the lot or, with no data, at random. Between neighboring houses go party walls. The lot
comes from an OSM parcel if there is one (`landuse=residential`, `place=plot` or a private garden with a
single house); otherwise, the boundary with the neighbor is the bisector between the two footprints (Voronoi diagram),
cut at the lot depth. If OSM already maps the enclosure (`barrier=fence|wall|hedge…`), that one is used
and no other is added. Everything goes in two nodes per tile, `FrontFences_<x>_<y>-col` (walls, fences and hedges,
with collision) and `FrontYards_<x>_<y>` (ground and shrubs), with the same materials as the OSM fences and
walls. `--no-front-yards` removes it.

### Tunnel portals

![Ramps to underground parking and stairs down to the metro](docs/tuneles.jpg)

Where an OpenStreetMap way goes underground (`tunnel=yes`) and meets an open-air way,
the portal is dug out (`TunnelPortals` node):

- **Cars:** a ramp between concrete walls that descends along the way leading to the portal, dark,
  with the tunnel continuing inward. Slope of 12 % on service roads and parking lots, 8 %
  on streets and 6 % on avenues and highways; clearance of 2.4 m, 4.2 m and 4.6 m.
  Above a street's portal goes a yellow-and-black warning stripe, and inside a row of
  lights on the tunnel ceiling.
- **Pedestrians** (sidewalks, footpaths and stairs in tunnels): a staircase with railings along the sides and above the portal.
- The portal is placed where the ground already covers the clearance and the slab. If the way leading to it isn't long enough
  (an intersection, a building or water comes first), the trench descends along the tunnel itself.
- The terrain, pavement, grass and ground patches have a hole right above the trench, and no
  trees, street lamps, signs or street furniture go there.
- If a whole portal doesn't fit below ground, the way stays as before: a protruding concrete box looks worse.

The portal has a concrete frame (pillars and lintel), lights on the walls and, if the tunnel has
`maxheight`, the maximum height sign before the entrance. A metro entrance (`railway=subway_entrance`)
that falls inside a building is drawn on its facade: a dark opening, frame and blue sign.

It is disabled with the `portals.enabled` rule. A covered passage under a building (`tunnel=building_passage`)
has no portal.

## Night lighting

![Night: lit windows, shopfronts and street lamps around the plaza](docs/noche.jpg)

With `--night-lights` (or the "Night lights" checkbox) the model is ready for a night scene:

- **One light per street lamp** (`KHR_lights_punctual` extension): a warm spotlight pointing at the ground from
  the lamp head. Godot imports them as `SpotLight3D`, grouped under the `LampLights` node.
- **Glowing materials:** each street lamp's head (`LampGlow`) and some of the windows on each
  facade, depending on what the building is used for: in housing about four in ten, with warm light; in
  offices and institutions a few, in white; in industry almost none; in retail, a mix. Each
  style has two patterns, spread across the buildings, so two neighbors don't look identical.
- **Pools of light on the ground** (`LampPools`): when there are more street lamps than `--max-lights`, the ones
  left without a real light get a faint translucent disc in the lamp's color, laid on the ground (it follows
  sidewalks and curbs). The street looks evenly lit without paying for more lights. `mapgen_night.gd` hides it
  during the day; `"lamps": {"pool": 0}` removes it.
- **Shop windows and signs** on the commercial ground floor (`Facade_Shopfront`): three out of four shops are
  lit, with the shop window lit from inside and the sign in its color.
- **Floodlit landmark buildings:** temples, palaces, museums and civic buildings up to
  80 m use a variant of their facade (`Facade_…_Lit`) whose walls glow with an even, warm tone.
- **Red beacons** (`AviationLight`) at the top of every building 45 m or taller.

![At night: lit shop windows and a floodlit landmark building](docs/noche_extras.jpg)

Shop windows, floodlighting and beacons are only emissive materials: they don't add any real lights to the
model and cost nothing extra to render.

A `.glb` doesn't store the environment (dark sky, ambient light, glow) or the logic for switching lights on
and off. That's what [`mapgen_night.gd`](docs/godot/addons/mapgen/mapgen_night.gd) is for: put it on a `Node3D`,
assign it the map, and its `night` property switches between day and night (it turns off the lights, sets the
window glow to zero and removes the night environment).

Hundreds of real-time lights are expensive. That's why the model carries at most `--max-lights` (300), spread
evenly across the map, with no shadows. The `.json` includes **all** positions in `lights.lamps`, with or without
`--night-lights`, so that on large maps a script can create lights only near the player. Intensity
is in candelas (150 by default) and is adjusted with `--light-intensity` or with `lamp_energy` in the script.

Engines limit how many lights can reach a single mesh (8 in Godot's *Mobile* and
*Compatibility* renderers). So that this doesn't leave streets dark, with night lights the ground, the
streets, the buildings and the street furniture are split into 40 m pieces (`Roads_t<x>_<y>`, etc.). Even so,
*Compatibility* draws at most 32 lights at once: if you need more, raise
`rendering/limits/opengl/max_renderable_lights` and `max_lights_per_object` in the project
settings, or use *Forward+*, which has no such cap.

The **street lamp color** is chosen by temperature with `--light-temperature` (in Kelvin) or with the
"Street lamp color" slider in the interface: 2000 K is sodium orange, 3000 K a warm LED
(the default), 4000 K neutral and 5500 K cool. The slider updates the preview instantly; the file
takes the color when it is generated.

### Traffic lights

Each traffic light is its own node, `TrafficLight_j<cruce>_p<fase>_<número>`, under `TrafficLights`, and its
three lights are separate pieces (`TrafficRed…`, `TrafficAmber…`, `TrafficGreen…`). Poles less than
45 m apart form a junction; within it, one street is phase 0 and the one crossing it is phase 1. If
OpenStreetMap draws the traffic light right at the corner, each incoming street gets its own, before the
junction. Without a script the model stays frozen in a believable moment (phase 0 green, phase 1 red), by day and
by night. With [`mapgen_traffic.gd`](docs/godot/addons/mapgen/mapgen_traffic.gd) they work: green, amber
and red per junction, with crossing streets in opposite phase and each junction offset from its neighbor. The
`.json` includes the list in `traffic_signals` (name, position, rotation, junction and phase). Where the junction has a
zebra crossing or two or more roads meet, the traffic light also has a pedestrian head (`TrafficWalk…`, red
while its phase is green), and a turn arrow if some lane only turns toward the far side;
`traffic_signals` flags this in `pedestrian` and `turn_arrow`.

## Game data: street graph, places and addresses

Besides the model, mapgen produces the data a game needs to move around the city. All of it comes
from OpenStreetMap and is in model coordinates (`[x, y, z]`: X east, Y up, −Z north, in meters),
with the height of the terrain or of the bridge deck, so a car or pedestrian following the points
stays on the rendered street.

### Street graph (`<nombre>_grafo.json`)

It goes in a separate file, next to the `.glb`: it is about as large as the rest of the `.json` (about 0.5 KB per
segment; a city center 500 m across is around 0.3 to 0.7 MB), so anyone who only wants lights or traffic lights doesn't
load it. The main `.json` points to it in `graph` (`file`, plus the `stats` summary). `--no-graph` skips it.

- Roads are **split at every node they share**: two streets are joined where they touch in OSM, and
  not where they merely cross at different levels (a bridge over an avenue).
- It is **clipped at the map edge**. Each cut is a node with `boundary: true`: that's where traffic enters and leaves.
- It includes **mapped sidewalks, paths, stairs and bike lanes** as a pedestrian layer, and the outline of pedestrian plazas.
- **One-way:** a segment always runs from `from` to `to` in the direction of travel (a road
  drawn backwards gets flipped). Roundabouts and motorways are one-way even if OSM doesn't say so;
  a dual-carriageway avenue is two series of one-way segments.
- **Tunnels, covered passages and indoor corridors** (stations, arcades) are in the graph even though the
  model doesn't draw them: `tunnel`, `covered` or `indoor`, with `in_model: false`. They are often what connects
  the two sides of a station or a motorway on foot.

```json
{
  "version": 1,
  "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; origen en el punto elegido",
  "country": "CL",
  "driving_side": "right",
  "bounds": [-200.0, -200.0, 200.0, 200.0],
  "speeds": {"urban": 50, "rural": 100, "motorway": 120, "living_street": 20, "service": 20, "track": 30},
  "stats": {"nodes": 211, "edges": 266, "length_m": 5354.7, "junctions": 115, "boundary_nodes": 18,
            "signal_nodes": 22, "components": 5, "largest_component_share": 0.9926,
            "car_m": 1698.2, "bicycle_m": 1611.7, "foot_m": 4699.1, "bridge_edges": 0, "tunnel_edges": 0, "indoor_edges": 2},
  "nodes": [
    {"id": 0, "position": [-8.23, -0.11, -28.22], "junction": true, "boundary": false, "signal": -1, "crossing": true}
  ],
  "edges": [
    {"id": 0, "from": 0, "to": 1, "length": 96.4, "highway": "secondary", "kind": "road", "name": "Catedral",
     "osm_id": 23393574, "width": 9.0, "lanes": 3, "lanes_forward": 3, "lanes_backward": 0, "oneway": true,
     "maxspeed": 50, "maxspeed_source": "default", "bridge": false, "tunnel": false, "in_model": true,
     "car": true, "bicycle": true, "foot": true,
     "points": [[-8.23, -0.11, -28.22], [-9.75, -0.13, -40.7]]}
  ],
  "attribution": "© colaboradores de OpenStreetMap (ODbL)"
}
```

`stats` summarizes the graph: `components` is how many mutually disconnected pieces it splits into (ignoring
direction) and `largest_component_share` is the fraction of road meters in the largest one. Having loose pieces
is normal: clipping leaves out the streets that connected them, and a motorway crosses the map without touching
local streets. `car_m`, `bicycle_m` and `foot_m` are the meters each mode can use.

**Nodes.** The `id` is its position in the list.

| Field | What it is |
|---|---|
| `position` | `[x, y, z]` in the model, at road surface height |
| `junction` | `true` if three or more segments meet there |
| `boundary` | `true` if it is a cut at the map edge: an entry or exit point |
| `signal` | Junction number of the traffic light at that node (the same as in `traffic_signals` and in the `TrafficLight_j<cruce>_…` nodes), or `-1` |
| `crossing` | `true` if it is an OSM pedestrian crossing |

**Segments.** The `id` is its position in the list; `from` and `to` are node ids.

| Field | What it is |
|---|---|
| `points` | Path from `from` to `to`, with height; the first and last are the nodes |
| `length` | Length in meters, following the terrain |
| `highway`, `kind` | OSM road type (`primary`, `residential`, `footway`, `steps`…) and whether it is a roadway (`road`) or a path (`path`) |
| `name`, `osm_id` | Street name (empty if it has none) and the OSM way it comes from |
| `width` | Width of the roadway or path, the same one the model uses |
| `lanes`, `lanes_forward`, `lanes_backward` | Total lanes, lanes in the segment's direction and against it. With a single two-way lane both are 1: it is shared. On paths, 0 |
| `oneway` | `true`: vehicles only go from `from` to `to`. Pedestrians walk both ways |
| `maxspeed`, `maxspeed_source` | Speed limit in km/h and where it comes from: `osm` (the `maxspeed` tag, converted if given in mph) or `default` (the country's general limit for that road type and setting). On paths, 0 |
| `bridge`, `tunnel` | Bridge (the height is the deck's) or tunnel (the height is a straight line between its portals) |
| `in_model` | `false` if the model doesn't draw that road: tunnels, covered passages, indoor corridors, and sidewalks or crossings that the model generates by rule |
| `car`, `bicycle`, `foot` | Who can use it, based on the road type and OSM access tags |

These also appear, only when they apply: `ref` (route number), `subtype` (`driveway`, `parking_aisle`,
`alley` on service roads; `sidewalk` or `crossing` on sidewalks), `roundabout`, `covered`, `indoor`, `layer`,
`oneway_bicycle: false` (cycling against the flow is allowed), `driving_side` (if the segment drives on a different
side than the rest of the map) and `signal_phase: [phase at from, phase at to]` (the phase, 0 or 1, of the traffic light
facing someone who reaches that node along the segment; `-1` where there is none).

Default speeds come from a per-country table (`urban`, `rural`, `motorway`; `speeds` shows
them) and can be changed with the `speeds` rule, for example `{"speeds": {"urban": 30, "service": 10}}`
in the `--rules` file.

### Places, buildings, addresses and streets (inside the `.json`)

`--no-places` skips them. `places` has the counts (how many places per category, buildings, addresses and streets).

```json
{
  "pois": [
    {"id": 12, "name": "Café Uno", "category": "food", "key": "amenity", "type": "cafe",
     "position": [10.0, 0.4, -10.0], "building": 728809111, "osm_type": "node", "osm_id": 4454014502,
     "address": {"street": "Merced", "housenumber": "860", "postcode": "8320000", "city": "Santiago", "unit": "12"},
     "tags": {"cuisine": "coffee_shop", "opening_hours": "Mo-Fr 08:00-20:00"}}
  ],
  "buildings": [
    {"id": 728809111, "name": "Galería Central", "type": "retail", "street": "Merced", "housenumber": "860",
     "postcode": "8320000", "city": "Santiago", "position": [20.0, 0.4, -20.0], "height": 12.5}
  ],
  "addresses": [
    {"street": "Estado", "housenumber": "99", "postcode": "", "city": "", "position": [120.0, 0.2, -60.0]}
  ],
  "streets": [
    {"name": "Merced", "highway": "residential", "length": 300.0, "position": [0.0, 0.1, 30.0]}
  ]
}
```

- **`pois`**: named places (`amenity`, `shop`, `tourism`, `leisure`, `office`, `craft`, `healthcare`,
  `historic`) plus public transport stops and stations, named or not. `category` is a grouping
  designed for games: `food`, `shop`, `health`, `education`, `finance`, `culture`, `worship`, `public`,
  `transport`, `lodging`, `tourism`, `leisure`, `office` or `other`; `key` and `type` are the original OSM
  tag. `building` is the `id` of the building that contains it (0 if it is outdoors). `address` and `tags`
  (`brand`, `cuisine`, `opening_hours`, `operator`, `religion`, `wheelchair`, `level`) only appear if OSM has them.
  A bus stop mapped as a pole, a platform and a stop position appears only once.
- **`buildings`**: buildings that have a name or address, or that contain some place. `id` is the
  OSM one (negative if the building comes from the footprint catalog), `type` is the `building` value, and `height`
  is the height it ended up with in the model. Addresses that OSM maps as points inside the building
  (entrances, shops) go into its record; if there are several, they all go in `addresses`.
- **`addresses`**: standalone addresses, the ones mapped as a point outside any building.
- **`streets`**: each named street, its dominant type, how many meters of it are inside the map, and a point
  on it (useful for a label). To find which street something is on, use the `name` of the graph segments.

### In Godot

[`mapgen_data.gd`](docs/godot/addons/mapgen/mapgen_data.gd) reads both files and answers the typical questions:

```gdscript
const MapgenData := preload("res://addons/mapgen/mapgen_data.gd")

var data := MapgenData.new()
if data.load_file("res://maps/santiago.json"):
    var route := data.find_path(auto.global_position, destino, "car")   # A*, respects one-way streets
    if route["found"]:
        print(route["length"], " m; ", route["points"].size(), " puntos")   # PackedVector3Array ready for a Path3D
    var a_pie := data.find_path(origen, destino, "foot")                 # sidewalks, paths and stairs
    var nodo := data.nearest_node(posicion, "car")                       # the nearest node a car can use
    for poi in data.pois("food"):                                        # by category or by OSM type ("cafe")
        print(poi["name"], " en ", data.poi_position(poi))
    var entradas := data.entry_nodes("car")                              # where cars appear
    var salidas := data.exit_nodes("car")                                # and where they disappear
```

| Function | What it does |
|---|---|
| `load_file(ruta)` | Loads the `.json` and the graph it points to. `false` if it can't (the reason is left in `error`) |
| `nearest_node(posición, modo)` | Nearest node; with a mode, only among those that mode can use |
| `find_path(desde, hasta, modo, por_tiempo)` | Shortest (or fastest) route between two positions: `{found, length, seconds, nodes, edges, points}` |
| `find_path_nodes(a, b, modo, por_tiempo)` | The same, between two nodes |
| `edges_from(nodo, modo)` | Segments you can leave a node by |
| `set_hidden_ways(túneles, interiores)` | Whether routes may use tunnels and indoor corridors (yes by default) |
| `boundary_nodes(modo)`, `entry_nodes(modo)`, `exit_nodes(modo)` | Map edge nodes: all of them, those you can enter by, and those you can exit by |
| `signal_phase(tramo, nodo)` | Phase of the traffic light facing someone who reaches the node along that segment |
| `pois(categoría)`, `poi_categories()`, `nearest_poi(posición, categoría)` | Places |
| `building(id)`, `pois_in_building(id)` | A building's record and the places it contains |
| `street_names()`, `street_at(posición)` | Streets |

The modes are `"car"` (respects one-way streets), `"bicycle"` (respects them except where riding against the
flow is allowed), `"foot"` (both directions) and `""` (any segment). Positions are model positions: if
the map is moved or rotated in your scene, convert them first with `mapa.to_local(...)`. When exporting the
game, add `*.json` to the non-resource files (*Export → Resources → Filters*), because
Godot doesn't include them on its own.

On a small map not every car route exists: a one-way street that crosses the map only leads
from its entry to its exit. `find_path` returns `found: false` in that case; for traffic it's best to
pick a node from `entry_nodes("car")` as the origin and one from `exit_nodes("car")` as the destination.

## Automatic scene check (`quality` and `mapgen check`)

For repeatable GLB inspections and screenshot comparisons in Godot 4.5.1 Forward+, see the [offline QA harness](examples/qa/README.md).

When each scene (or each segment of a corridor) is finished, the generator checks what it built against general rules
and writes the `quality` section into its `.json`, plus a summary in `notes`. It doesn't change any geometry:
it only reports. It looks for buildings whose box crosses a track where the train would pass (`edificio_sobre_via`), water
covering an absurd fraction of the scene, such as from a wrongly set river `width` (`agua_excesiva`), vehicles
overlapping or stuck inside a building, trees, street furniture and vehicles floating above or buried in the
surface below them (terrain, roadway, bridge or platform), ground floors sitting on top of a roadway or a
sidewalk (`calle_tapada`, `vereda_tapada`; over an alley or only at the edge of the roadway it is a warning, because
OSM widths are approximate) and impossible heights, floor counts, widths or lanes in the OSM tags
(`etiqueta_imposible`). Each finding has `type`, `severity` (`error` or `aviso`), `position` (Godot
axes), `message` and, when known, `osm_id` with `osm_url` and `edit_url` so you can fix it in the OSM
editor; `counts` counts them all, and up to 100 of each type are kept. All lookups use `STRtree`:
the check takes less than a second per scene. `--no-quality` turns it off.

`mapgen check <archivo.glb | carpeta>` checks output that has already been generated (a map, a corridor or a map in
parts) by reading the `.glb` mesh and the `.json` next to it, and lists what it finds; with `--write` it saves
the result into the `quality` section of each `.json`, and with `--json` it prints it in full. From the `.glb` alone
the buildings' `osm_id`s and the OSM tags are unknown: impossible tags are taken from the previous check
saved in the `.json`, or from the street widths it contains.

## Known limitations

- **Urban detail:** a parking lot without its aisles mapped arranges cars according to its bounding
  rectangle. Signs use a single font; the pictogram for an unnamed shop covers the most common
  trades and the rest get a generic one. High-voltage lines only exist where OSM has the line mapped; neighborhood lines are inferred and may be missing or extra where the real network differs.

- **Corridor:** the level of a lake or river is computed per segment, so a body of water that crosses a
  cut can end up a few centimeters off between one side and the other (the terrain and streets do
  match). The base ground and the context (city or countryside) are also decided per segment. Neighbors are stitched
  together when generated in order: if you redo a single segment, use `--restart` to redo the whole line.
- **The street graph joins roads where OpenStreetMap joins them.** A badly connected street in OSM is
  also disconnected in the graph, and a small map can cut a one-way street so that you can't
  get back to it without leaving the map.
- **Pedestrian plazas are traversed along their outline,** not diagonally. Tunnels are in the graph
  but not in the model: their height is a straight line between the two portals. Indoor corridors are at
  terrain height, with no distinction between floors.
- **Default speeds are each country's general limits,** not each street's: they apply when OSM
  has no `maxspeed`. Places and addresses are only as complete as OSM is in the area.

- **Godot was tested with *Compatibility* and *Forward+*** (4.5, without a graphics card): on *Mobile*, light intensity may need adjusting with `lamp_energy`.
- **Traffic lights have only two phases per junction:** the pedestrian head and the arrow follow their street's phase, with no exclusive turn or pedestrian phase. Lit windows repeat with the facade texture (two patterns per style).

- **Tunnel portals:** only where the tunnel joins an open-air road in OSM and there is room for the
  cutting. The frame is generic, with no gate or tunnel name.
- **Cuttings and embankments:** depth and height come from the rule, not reality (OSM doesn't
  record them); a one-sided cutting (`cutting=left|right`) drops half on both sides, and the slope is
  always earth. A railway bridge's embankment is earth only where it fits; otherwise it is a wall.
- **Railway:** signals and catenary poles go on the side given by the country's road driving
  direction (OSM rarely says which side trains run on), signals always show green, and
  level crossing barriers are always up.
- **Arrows and special lanes depend on OSM.** Where nobody tagged `turn:lanes`, `lanes:both_ways`, bike lanes or parking, the street only gets its lane lines.
- **Signs:** STOP, yield, speed limit, no entry, roundabout, parking, pedestrian crossing and maximum height, in Vienna or MUTCD style; no local variants (the triangular Japanese STOP sign, for example).
- **A median only appears between two roadways mapped separately** in OSM; an avenue mapped as a single line doesn't have one.
- **A short bridge over another street ends up steep** if its approaches have junctions right next to the bridge and there is no room for the ramp.

- **Climate is a rough approximation.** It comes from latitude, elevation and a table of large regions,
  not from climate data: at the edges of a region or in a microclimate it can be wrong. `--climate` overrides it.
- **Ships and containers are the ones from the satellite photo's date,** not today's, and they are generic:
  the type (container ship, bulk carrier, gray warship, general cargo or boat) is guessed from the shape and
  color seen from above, and can be wrong: a thin gray merchant ship can come out as a warship, and an
  oil tanker comes out as a bulk carrier. None is a model of the real ship. A ship very close to
  another of the same color can come out as a single wide one, a launch under 10 m isn't seen, and a
  long shadow on the water can lengthen a hull. White container stacks in shadow or gray ones like the
  pavement get lost, and a white roof that OSM doesn't have can fill up with containers. Gantry
  cranes are placed by rule, one every 100 m, not from the photo, and only where there is a mapped container terminal.
- **Boats depend on OSM.** They only appear where there is a marina, a mooring edge or a mapped
  mooring, and they come in three generic shapes. Vertical quays are decided by the shore's ground
  or by a nearby `man_made=quay`; without one, a stone quay next to a park ends up as a slope. The
  edge height is an estimate, and the timber or steel wall is flat, with no modeled piles or sheet piling.
- **Water level comes from elevation,** which has several meters of error: a lake can end up somewhat
  higher or lower than the real one, and a lock or dam with less than 2.5 m of drop is lost. The
  low coastline is an estimate: the edge sits 2 m above the sea even if the real one is at 1 or 5, and a
  built-up coast with no streets, buildings or straight shoreline nearby (an unmapped port) can stay high.
- **Shop windows depend on OSM:** they go where the shop is tagged on the building or on a point
  inside it, on the walls from which a street is seen head-on less than 30 m away. If a shop's
  street isn't mapped, only its wall closest to one gets shop windows.
- **Facades are not photos.** They are generic textures per building type; only the color is taken from the photos.
- **A landmark building doesn't end up identical to the real one.** Its facade type, color, height and roof are improved,
  but towers, columns or ornaments that aren't mapped in OSM are not rebuilt.
- **Not all of them have a record.** Without a Wikidata entry or a daytime exterior photo, the building keeps the palette color.
- **Airports:** the markings follow the general ICAO pattern (no taxiway signs); without `ref`, the runway number comes from the true heading, which can differ from the magnetic one by one number, and a parking stand mapped as a point only gets a lead-in line if there is a taxiway within 150 m. There are no airplanes.
- **Real color depends on photos being available.** Without a Mapillary token, most countries will have few or none.
- **Sidewalks follow the rule, not reality.** Their width is the rule's or the OSM tag's, not a measurement.
- **Height depends on OSM.** Where there is no height or floor count, it is estimated from the building's type and size.
- **Borders between ground types are sharp.** With tiling materials, the change from grass to dirt is a line
  and not a gradient. `--ground catalog` gives smooth transitions, at the cost of looking blurry up close.
- **Image reading is sometimes wrong.** A roof not mapped in OSM or reddish pavement can
  end up as dirt. Mapping the area in OpenStreetMap fixes it.
- **The roof color of tall buildings isn't read.** The image isn't perfectly vertical, and above
  30 m of height what you see over the footprint is no longer its roof: they get a neutral gray.
- **Elevation has about 30 m of real detail.** It works for hills and slopes, not for stairways or walls.
  The false bumps left by buildings are flattened with an [adjustable rule](docs/reglas.md#relieve-falso-terrainflatten).
- **Uneven coverage.** Where OSM has little data, buildings and trees come from automatic sources:
  footprints can be shifted a couple of meters or missing under trees, height is estimated, and a
  placed tree marks where there is canopy, not each real trunk.

## Data and licenses

The program is free software under the MIT license: see [LICENSE](LICENSE). The license covers the code;
the data each model is built from has its own licenses, listed here.

The generated model contains third-party data; if you publish it, include these attributions
(they also come inside the `.json`):

- Geometry, street graph, places and addresses: © OpenStreetMap contributors, ODbL license.
  For each place only its name, type and postal address are kept; phone numbers, emails and websites are not copied.
- Imagery: © Esri, Maxar, Earthstar Geographics and the GIS user community. By default it is only read as a
  reference and does not end up in the model. If you use `--ground satellite`, the textures are the imagery: check the
  [Esri terms of use](https://www.esri.com/en-us/legal/terms/full-master-agreement) before
  distributing a game with them, or use another provider with `--imagery-url`.
- Material textures: Poly Haven and ambientCG, CC0 license (no attribution required).
- [Bundled street furniture and shrub](docs/asset-library/README.md) from Poly Haven under CC0.
- Buildings missing from OSM: Microsoft Global ML Building Footprints, ODbL license.
- Elevation: Mapzen Terrain Tiles (AWS Open Data).
- Street photos: Panoramax and Mapillary, CC BY-SA license. Only their color is used; the photos are not included in the model.

### Libraries bundled in the package

The web interface ships unmodified copies of two third-party libraries. Their licenses are next to
them and must be kept when redistributing `mapgen`:

- [Leaflet](https://leafletjs.com) 1.9.4, 2-clause BSD license: `mapgen/web/vendor/leaflet/LICENSE`.
- [three.js](https://threejs.org) 0.160.0 (the core, `GLTFLoader`, `OrbitControls` and `BufferGeometryUtils`),
  MIT license: `mapgen/web/vendor/three/LICENSE`.

Which files they are and how to update them is described in [`mapgen/web/vendor/LEEME.md`](mapgen/web/vendor/LEEME.md).

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests don't use the network. The version is written in a single place, `mapgen/__init__.py`; from there
`pyproject.toml`, `mapgen --version` and the download identification pick it up.

### World test suite

To check that a change doesn't break other places in the world there is a separate suite, which does use the
network and takes several minutes. It generates 18 places on every continent (historic centers, countryside,
desert, mountains, canals, motorway interchanges) and compares country, driving side, setting type,
terrain, counts of buildings, streets, trees, bridges and barriers, and the ground type distribution against a
reference stored in `tests/world/expected.json`:

```bash
MAPGEN_WORLD=1 pytest tests/test_world.py
```

The 18 places imported and rendered in Godot 4.5, by day and by night:

![The 18 suite places in Godot](docs/mundo.jpg)

Since OpenStreetMap changes over time, the comparison has some tolerance. If a change moves the
numbers on purpose, this shows the new table and refreshes the reference:

```bash
python tests/world/snapshot.py --update
```

The places are in `tests/world/places.json`; adding one means adding a line. The suite doesn't store
images or models in the repository.
