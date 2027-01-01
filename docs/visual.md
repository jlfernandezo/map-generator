# Vehicles, water and harbours

English · [Español](visual.es.md)

The web app and Godot panel start on **Medium**. Omitting `--visual` preserves the configured CLI rules. Enable `--traffic` or `--parked-cars` to populate streets. Custom `--models` take precedence.

| Profile | Vehicles | Water and harbours |
| --- | --- | --- |
| `low` | Lightweight fleet | Shared material and basic geometry |
| `medium` | Standard fleet | Shared material and basic geometry |
| `high` | Section-built bodies, 20-sided wheels and separate lights | Contextual water, section-built hulls, terminals and equipment |
| `ultra` | 24-sided wheels, translucent glass, seats, dashboard and steering wheel | More merchant hull sections, denser crane ladders and railings |

On High and Ultra the Godot plugin switches to the standard fleet at 38 m from each group centre with 2 m of hysteresis. Groups span up to 36 m per axis. The web viewer hides distant copies. In other engines, apply `extras.mapgen_range_begin` and `extras.mapgen_range` to avoid drawing both levels. With `--instancing`, geometry and transforms are shared. Importers must support `EXT_mesh_gpu_instancing`.

## Model comparisons

Medium on the left and Ultra on the right. The first two pairs show Blender test scenes. The third uses the Valparaíso map.

![Vehicles](visual-cars.jpg)

![Bulk carrier and crane](visual-ship.jpg)

![Valparaíso terminal](visual-port.jpg)

## Reproduce the pilot

Save the rules to skip logo lookups in `pilot.json`. Reuse the same cache for all runs. If optional nautical data is missing, run High online once.

```json
{"shop_signs":{"logos":false},"station_signs":{"logos":false}}
```

```sh
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual medium -o medium.glb
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual high --offline -o high.glb
mapgen generate -33.0338 -71.631 --radius 480 --traffic --parked-cars --no-photos --no-ml-buildings --no-landmarks --no-download-textures --instancing --rules pilot.json --visual ultra --offline -o ultra.glb
```

Each cell gives GLB bytes and triangles including copies and both levels of detail. Godot draws one level per group. The first three rows use 630 vehicles within a 480 m radius in Valparaíso. The remaining rows use the world test areas with the same exclusions and no added traffic. The baseline is `e428236`. Public data may change.

| Scene | Before | After |
| --- | ---: | ---: |
| Medium | 48 642 880 / 1 159 025 | 45 843 656 / 1 135 075 |
| High | 54 528 132 / 2 231 925 | 48 970 884 / 2 386 829 |
| Ultra | 57 142 572 / 2 525 105 | 50 527 532 / 2 680 009 |
| Dubai | 14 758 232 / 428 357 | 9 036 472 / 211 203 |
| Cairo | 28 522 504 / 505 632 | 27 121 832 / 472 949 |
| Valparaíso | 37 779 408 / 594 950 | 37 656 140 / 590 286 |
| Zermatt | 35 261 540 / 809 873 | 35 261 540 / 809 873 |

The Cairo row describes the earlier global plane experiment. The current `terrain.flatten.street_plane` compares each block with nearby streets and is enabled by default. Using identical footprints, Cairo went from 45 stepped buildings to 26. The mixed hillside and waterfront case in Valparaíso retained all 621 buildings, with unchanged mean and maximum heights of 14.22 and 80.89 m.

## Water in Godot

[Godot 4.5.1 Gerstner waves, quality controls and CPU sampling for boats (Spanish)](gerstner.md)

Update the entire `docs/godot/addons/mapgen` directory, enable the plugin and reimport the GLBs. High and Ultra use 14 m bands of vertex colour and synchronised waves between types of level water. Forward+ adds Fresnel, depth-based opacity and contact foam. Mobile and Compatibility use fixed 0.9 opacity without sampling depth. Water renders at priority 0 and soft ground at −1. Disabling water levels (`--no-level-water`) keeps the standard material. The web viewer pauses waves when hidden, with reduced motion or with `?hq=0`.

## Godot measurements

Godot 4.7.2 Forward+, 640 × 360, 6 warm-up frames and 20 measured frames. CPU rendering via llvmpipe. These figures depend on system load and do not predict GPU performance.

| Street with traffic | FPS before | FPS after |
| --- | ---: | ---: |
| Medium | 6.79 | 5.41 |
| High | 5.40 | 8.02 |
| Ultra | 3.53 | 8.28 |

On the pilot, the automated review reported the same 7 errors and 121 warnings on the baseline and the PR, mainly where buildings overlap roads or sidewalks.

The High comparison uses the same GLB with the standard material and the plugin shader. Variation in these short samples precludes claiming a speedup.

| View | Standard FPS | Shader FPS |
| --- | ---: | ---: |
| Harbour | 6.74 | 7.29 |
| Coast | 10.62 | 10.50 |

## Godot comparisons

Baseline on the left and changes on the right, with the same camera for each pair. Street, harbour and coast use High.

![Street](visual/street.jpg)

![Harbour](visual/port.jpg)

![Coast](visual/coast.jpg)

![Dubai from above](visual/dubai-air.jpg)

![Dubai at ground level](visual/dubai-ground.jpg)

![Cairo](visual/cairo.jpg)

![Valparaíso](visual/valparaiso.jpg)

![Zermatt](visual/alps.jpg)

## Scope

- Detailed bodies cover sedans, hatchbacks, SUVs, pickups and taxis. Buses, motorcycles, vans and trucks retain their existing models. Ultra places the steering wheel according to the configured or inferred traffic side for both parked and moving cars. Plates are illustrative.
- Ship proportions, colour and brightness suggest tug, fishing boat, yacht, tanker and cruise ship variants. Two contrasting bands over water help position cranes. Otherwise the configured spacing applies. Supports outside the map or in water are discarded.
- Yards mix standard and high-cube containers in 20 and 40 ft lengths. Equipment goes in free space. Layout, ground height and moorings depend on available sources.

Map data from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
