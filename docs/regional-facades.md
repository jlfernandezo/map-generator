# Regional PBR facade profiles

Pass a project JSON file using `--rules`. Mapgen keeps the existing generation
rules when the list is empty. The following example illustrates how a map
author could describe a surveyed district. The weights are illustrative.

```json
{
  "buildings": {
    "facade_region": "old-port",
    "facade_profiles": [
      {"region": "old-port", "use": "apartments", "until": 1945,
       "weights": {"classic": 3, "wide_brick": 1}},
      {"country": "GB", "use": "office", "since": 1950, "until": 1985,
       "weights": {"grid": 1, "panel_concrete": 2}},
      {"use": "office", "weights": {"glass": 2, "panels": 1}}
    ]
  },
  "tags": {"way/123": {"mapgen:facade": "brick"}}
}
```

- The first matching rule wins. Omit a selector for a wildcard.
- `region` matches a project-defined name for this generation. By default
  `facade_region` is `auto`, using Mapgen's climate code, e.g. `temperate`.
  `country` matches the map country code. Neither selector splits a map at
  borders. Use separate rule files for different districts.
- `use` matches the exact OSM value of `building:use`, then `building` or
  `building:part` if absent. Inclusive years refer to the recorded construction
  year. A missing year skips rows with either time bound.
- Use positive numeric weights up to 1e12. Choice depends on the OSM ID and
  sorted profile names, so reordering JSON keys or regenerating a map is safe.
- Available profiles include classic, balconies, wide, shutters, loggias,
  glass, ribbon, grid, panels, brick, wide_brick, board_concrete and
  panel_concrete. Each uses a shared color, normal and ORM texture set.
  Material counts scale with the profiles in use and their night variants.
- Explicit `mapgen:facade` choices for ordinary buildings take priority.
  Regional choices yield to recorded facade materials and street photo
  evidence. Landmarks, iconic structures, open roofs and styles outside the
  residential, office, brick and concrete families retain their own treatment.
  Detailed facades must be enabled.

Check `stats.building_details.regional_facades` in the generation summary for
selected profile counts. This entry is absent when no rules match. For
measured facade spacing and balconies see [reference measurements](road-flow.md).
