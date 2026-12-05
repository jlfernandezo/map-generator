"""Clima aproximado de cualquier punto del mundo, sin descargar nada.

Sirve para elegir qué árboles plantar (especies, tamaños, densidad) y qué techo es lo normal
cuando OpenStreetMap no lo dice. Es una clasificación gruesa, al estilo de Köppen, hecha con:

* la latitud y la altura (temperatura media estimada: baja ~6,5 °C por kilómetro de altura);
* una tabla de grandes regiones secas, mediterráneas y de sabana (rectángulos de latitud y longitud);
* lo que se ve en el lugar: cuánto suelo verde o seco hay en la imagen y en OSM, y las etiquetas
  ``leaf_type``, ``species`` y ``genus`` de los árboles y bosques mapeados.

Las etiquetas explícitas de cada árbol siempre mandan; esto solo decide lo que no viene etiquetado.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Regiones: (clase, latitud sur, latitud norte, longitud oeste, longitud este). Gana la primera que contiene el punto.
REGIONS = (
    # --- mediterráneo: inviernos lluviosos y veranos secos
    ("mediterranean", 32.0, 40.5, -124.5, -116.5),  # California
    ("mediterranean", -38.5, -30.0, -74.0, -70.0),  # Chile central
    ("mediterranean", 33.0, 44.8, -10.0, 37.0),  # cuenca del Mediterráneo
    ("mediterranean", 30.0, 37.5, -10.0, 11.5),  # costa del Magreb
    ("mediterranean", 31.0, 37.0, 34.0, 37.0),  # Levante
    ("mediterranean", -35.5, -30.0, 114.5, 120.0),  # suroeste de Australia
    ("mediterranean", -38.5, -32.5, 134.0, 141.5),  # sur de Australia
    ("mediterranean", -35.0, -31.0, 17.0, 21.0),  # El Cabo
    # --- seco
    ("arid", 16.0, 33.0, -17.5, 35.0),  # Sahara
    ("arid", 12.0, 33.0, 35.0, 60.0),  # Arabia y Oriente Medio
    ("arid", 24.0, 45.0, 48.0, 75.0),  # Irán y Asia Central
    ("arid", 36.0, 47.0, 75.0, 110.0),  # Taklamakán y Gobi
    ("arid", 42.0, 50.0, 45.0, 85.0),  # estepa kazaja
    ("arid", 23.0, 30.0, 67.0, 75.0),  # Thar
    ("arid", 1.0, 12.0, 41.0, 51.5),  # Cuerno de África
    ("arid", -31.0, -17.0, 11.5, 25.0),  # Namib y Kalahari
    ("arid", -32.0, -19.0, 115.0, 145.0),  # interior de Australia
    ("arid", -30.0, -17.5, -72.0, -67.0),  # Atacama y puna
    ("arid", -17.5, -4.0, -82.0, -75.5),  # costa del Perú
    ("arid", -17.5, -14.5, -75.5, -70.0),  # sur del Perú
    ("arid", -52.0, -27.0, -70.5, -65.0),  # Cuyo y estepa patagónica
    ("arid", 22.5, 42.0, -119.5, -100.0),  # suroeste de Norteamérica
    ("arid", 22.5, 32.0, -116.5, -109.0),  # Baja California y Sonora
    # --- sabana y trópico seco: una estación seca larga
    ("tropical_dry", 8.0, 16.0, -17.5, 41.0),  # Sahel
    ("tropical_dry", -12.0, 5.0, 29.5, 42.0),  # África oriental
    ("tropical_dry", -27.0, -10.0, 20.0, 36.0),  # África austral
    ("tropical_dry", -19.0, -11.0, 122.0, 146.5),  # norte de Australia
    ("tropical_dry", -20.0, -3.0, -50.0, -36.0),  # Cerrado y Caatinga
    ("tropical_dry", -27.0, -18.0, -64.0, -57.0),  # Gran Chaco
    ("tropical_dry", 5.0, 10.5, -72.0, -62.0),  # Llanos
    ("tropical_dry", 12.0, 24.0, 73.0, 82.0),  # Decán
)

NAMES = {
    "tropical_wet": "tropical húmedo", "tropical_dry": "sabana o trópico seco", "arid_hot": "desierto cálido",
    "arid_cold": "estepa o desierto frío", "mediterranean": "mediterráneo", "subtropical": "subtropical húmedo",
    "temperate": "templado", "boreal": "frío de bosque de coníferas", "subpolar": "frío, cerca del límite de los árboles",
    "alpine": "alta montaña, sobre el límite de los árboles", "polar": "polar",
}  # fmt: skip

# Por clase: mezcla de especies de lo que crece solo (``mix``: bosques y árboles vistos en la imagen) y de lo
# plantado (``planted``: calles, parques, árboles sueltos), altura (mín, máx) por especie en metros,
# separación entre árboles en bosques y en parques, y techo normal de las casas (None = el de las reglas).
PROFILES = {
    "tropical_wet": dict(mix={"broadleaf": 0.80, "palm": 0.18, "conifer": 0.02}, planted={"broadleaf": 0.65, "palm": 0.35},
                         heights={"broadleaf": (9.0, 20.0), "palm": (8.0, 16.0)}, wood=7.0, park=20.0, house_roof="hipped"),
    "tropical_dry": dict(mix={"acacia": 0.55, "broadleaf": 0.25, "shrub": 0.20}, planted={"broadleaf": 0.45, "acacia": 0.30, "palm": 0.25},
                         heights={"broadleaf": (6.0, 12.0)}, wood=13.0, park=26.0, house_roof="hipped"),
    "arid_hot": dict(mix={"shrub": 0.55, "acacia": 0.35, "palm": 0.07, "broadleaf": 0.03}, planted={"palm": 0.50, "acacia": 0.30, "broadleaf": 0.20},
                     heights={"broadleaf": (4.0, 8.0), "palm": (6.0, 13.0), "acacia": (3.5, 7.0)}, wood=18.0, park=30.0, house_roof="flat"),
    "arid_cold": dict(mix={"shrub": 0.70, "broadleaf": 0.20, "conifer": 0.10}, planted={"broadleaf": 0.60, "cypress": 0.30, "conifer": 0.10},
                      heights={"broadleaf": (5.0, 10.0), "conifer": (6.0, 11.0)}, wood=16.0, park=28.0, house_roof=None),
    "mediterranean": dict(mix={"broadleaf": 0.46, "shrub": 0.22, "conifer": 0.20, "cypress": 0.12},
                          planted={"broadleaf": 0.50, "cypress": 0.20, "conifer": 0.15, "palm": 0.15},
                          heights={"broadleaf": (5.0, 10.0), "conifer": (8.0, 14.0), "palm": (7.0, 13.0)}, wood=10.0, park=22.0, house_roof=None),
    "subtropical": dict(mix={"broadleaf": 0.84, "conifer": 0.12, "palm": 0.04}, planted={"broadleaf": 0.72, "palm": 0.14, "conifer": 0.08, "cypress": 0.06},
                        heights={"broadleaf": (7.0, 15.0)}, wood=8.0, park=22.0, house_roof=None),
    "temperate": dict(mix={"broadleaf": 0.82, "conifer": 0.18}, planted={"broadleaf": 0.82, "conifer": 0.10, "cypress": 0.08},
                      heights={"broadleaf": (7.0, 16.0)}, wood=8.0, park=22.0, house_roof=None),
    "boreal": dict(mix={"conifer": 0.58, "broadleaf": 0.37, "shrub": 0.05}, planted={"broadleaf": 0.60, "conifer": 0.40},
                   heights={"conifer": (9.0, 18.0), "broadleaf": (6.0, 12.0)}, wood=7.0, park=22.0, house_roof="gabled"),
    "subpolar": dict(mix={"broadleaf": 0.40, "conifer": 0.30, "shrub": 0.30}, planted={"broadleaf": 0.65, "conifer": 0.35},
                     heights={"broadleaf": (4.0, 8.0), "conifer": (5.0, 10.0)}, wood=10.0, park=28.0, house_roof="gabled"),
    "alpine": dict(mix={"shrub": 0.80, "conifer": 0.20}, planted={"conifer": 0.60, "broadleaf": 0.40},
                   heights={"conifer": (3.5, 7.0), "broadleaf": (3.0, 6.0)}, wood=14.0, park=40.0, house_roof="gabled"),
    "polar": dict(mix={"shrub": 1.0}, planted={"conifer": 0.50, "broadleaf": 0.50},
                  heights={"broadleaf": (2.5, 4.0), "conifer": (2.5, 5.0), "shrub": (0.5, 1.0)}, wood=25.0, park=60.0, house_roof="gabled"),
}  # fmt: skip
DEFAULT_HEIGHTS = {"broadleaf": (6.0, 12.0), "conifer": (9.0, 16.0), "palm": (8.0, 14.0), "cypress": (8.0, 15.0), "acacia": (4.5, 9.0), "shrub": (0.8, 2.2)}
# Un paso hacia lo más seco o lo más húmedo, cuando lo que se ve en el lugar contradice la tabla.
DRIER = {"tropical_wet": "tropical_dry", "tropical_dry": "arid_hot", "subtropical": "mediterranean", "temperate": "arid_cold", "mediterranean": "arid_hot"}
WETTER = {"arid_hot": "tropical_dry", "arid_cold": "temperate", "tropical_dry": "tropical_wet"}


@dataclass
class Climate:
    code: str
    temperature: float  # media anual estimada, °C
    reasons: list[str] = field(default_factory=list)
    mix: dict[str, float] = field(default_factory=dict)  # lo que crece solo
    planted: dict[str, float] = field(default_factory=dict)  # lo plantado
    forced: bool = False

    @property
    def name(self) -> str:
        return NAMES[self.code]

    @property
    def profile(self) -> dict:
        return PROFILES[self.code]

    def heights(self, species: str) -> tuple[float, float]:
        return self.profile["heights"].get(species) or DEFAULT_HEIGHTS[species]

    def planted_mix(self) -> dict[str, float]:
        """Mezcla para árboles plantados (calles, parques, árboles sueltos de OSM): sin matorrales."""
        return dict(self.planted)

    def summary(self) -> dict:
        return {
            "climate": self.code,
            "climate_name": self.name,
            "estimated_mean_temperature_c": round(self.temperature, 1),
            "why": self.reasons,
            "wild_mix": {k: round(v, 2) for k, v in sorted(self.mix.items(), key=lambda kv: -kv[1])},
            "planted_mix": {k: round(v, 2) for k, v in sorted(self.planted.items(), key=lambda kv: -kv[1])},
            "wood_spacing_m": self.profile["wood"],
            "park_spacing_m": self.profile["park"],
        }


def mean_temperature(lat: float, elevation: float) -> float:
    """Temperatura media anual aproximada (°C) a esa latitud y altura."""
    away = abs(lat)
    sea_level = 27.0 - 0.5 * max(0.0, min(away, 55.0) - 15.0) - 0.7 * max(0.0, away - 55.0)
    return sea_level - 6.5 * max(0.0, elevation) / 1000.0


def treeline(lat: float) -> float:
    """Altura (m) hasta donde crecen árboles a esa latitud: ~4.000 m en el trópico, el nivel del mar cerca de los polos."""
    away = abs(lat)
    points = ((0.0, 4000.0), (30.0, 4000.0), (46.0, 2200.0), (62.0, 700.0), (70.0, 0.0), (90.0, -1500.0))
    for (a0, h0), (a1, h1) in zip(points[:-1], points[1:]):
        if away <= a1:
            height = h0 + (h1 - h0) * (away - a0) / (a1 - a0)
            break
    # En el hemisferio sur, más oceánico y con veranos frescos, el límite queda bastante más abajo.
    return height * 0.65 if lat < -35.0 else height


def region(lat: float, lon: float) -> str | None:
    for code, south, north, west, east in REGIONS:
        if south <= lat <= north and west <= lon <= east:
            return code
    return None


def classify(lat: float, lon: float, elevation: float = 0.0, evidence: dict | None = None, forced: str | None = None) -> Climate:
    """Clase de clima del punto.

    ``evidence`` puede traer ``surfaces`` (fracción de cada suelo a la vista; solo se usa fuera de la ciudad, donde
    el riego no engaña), ``urban`` y ``tagged`` (cuántos árboles o bosques de OSM traen cada especie).
    ``forced`` fija la clase a mano.
    """
    evidence = evidence or {}
    temp = mean_temperature(lat, elevation)
    limit = treeline(lat)
    reasons = [f"latitud {abs(lat):.1f}° {'S' if lat < 0 else 'N'} y {max(0.0, elevation):.0f} m de altura: unos {temp:.0f} °C de media anual"]
    if forced and forced != "auto":
        if forced not in PROFILES:
            raise ValueError(f"Clima desconocido: {forced}. Opciones: auto, {', '.join(PROFILES)}")
        climate = Climate(forced, temp, [f"clima fijado a mano: {NAMES[forced]}"], forced=True)
    else:
        zone = region(lat, lon)
        if elevation > limit + 900.0 or limit < -300.0:
            code = "polar"
            reasons.append("demasiado frío para que crezcan árboles")
        elif elevation > limit:
            code = "alpine"
            reasons.append(f"sobre el límite de los árboles, que a esa latitud ronda los {max(0.0, limit):.0f} m")
        elif elevation > limit - 500.0 or temp < 2.5:
            code = "subpolar"
            reasons.append("cerca del límite de los árboles: crecen pocos y bajos")
        elif zone == "arid":
            code = "arid_hot" if temp >= 14.0 else "arid_cold"
            reasons.append("dentro de una de las grandes regiones secas del mundo")
        elif zone == "mediterranean" and temp >= 9.0:
            code = "mediterranean"
            reasons.append("dentro de una región de clima mediterráneo")
        elif zone == "tropical_dry" and temp >= 14.0:
            code = "tropical_dry"
            reasons.append("dentro de una región de sabana o trópico con estación seca")
        elif temp < 8.0:
            code = "boreal"
        elif abs(lat) < 23.5 and temp >= 18.0:
            code = "tropical_wet"
        elif temp >= 15.0:
            code = "subtropical"
        else:
            code = "temperate"
        climate = Climate(code, temp, reasons)
        if not evidence.get("urban"):
            _apply_surfaces(climate, evidence.get("surfaces") or {})
    climate.mix = dict(climate.profile["mix"])
    climate.planted = dict(climate.profile["planted"])
    _apply_tags(climate, evidence.get("tagged") or {})
    return climate


def _apply_surfaces(climate: Climate, surfaces: dict) -> None:
    """Lo que se ve en el lugar corrige la tabla: mucho suelo desnudo seca la clase; mucho verde la humedece."""
    green = surfaces.get("grass", 0.0) + surfaces.get("forest", 0.0) + 0.5 * surfaces.get("farmland", 0.0)
    dry = surfaces.get("sand", 0.0) + surfaces.get("dirt", 0.0) + surfaces.get("rock", 0.0) + 0.5 * surfaces.get("scrub", 0.0)
    snow = surfaces.get("snow", 0.0)
    natural = green + dry + 0.5 * surfaces.get("scrub", 0.0) + 0.5 * surfaces.get("farmland", 0.0)
    if snow > 0.3 and climate.code not in ("alpine", "polar", "subpolar"):
        climate.reasons.append(f"nieve en el {snow:.0%} del suelo a la vista: se trata como alta montaña")
        climate.code = "alpine"
        return
    if natural < 0.25:
        return  # casi todo es ciudad: no hay suelo natural suficiente para opinar
    share = dry / max(1e-6, green + dry)
    if share > 0.8 and climate.code in DRIER:
        climate.reasons.append(f"el {share:.0%} del suelo natural a la vista es tierra, arena o roca: un paso más seco que lo esperado por la región")
        climate.code = DRIER[climate.code]
    elif share < 0.2 and climate.code in WETTER:
        climate.reasons.append(f"el {1 - share:.0%} del suelo natural a la vista es verde: un paso más húmedo que lo esperado por la región")
        climate.code = WETTER[climate.code]


def _apply_tags(climate: Climate, tagged: dict) -> None:
    """Si OSM trae la especie de varios árboles o bosques del lugar, las mezclas se acercan a lo que hay."""
    total = sum(tagged.values())
    if total < 8:
        return
    seen = {k: v / total for k, v in tagged.items()}
    for name in ("mix", "planted"):
        base = getattr(climate, name)
        mixed = {k: 0.5 * base.get(k, 0.0) + 0.5 * seen.get(k, 0.0) for k in set(base) | set(seen)}
        setattr(climate, name, {k: v for k, v in mixed.items() if v > 0.005 and not (name == "planted" and k == "shrub")})
    listed = ", ".join(f"{k} {v:.0%}" for k, v in sorted(seen.items(), key=lambda kv: -kv[1]))
    climate.reasons.append(f"{total:.0f} árboles o bosques de OpenStreetMap traen especie ({listed}): la mezcla se acerca a eso")


def pick(mix: dict[str, float], value: float) -> str:
    """Especie que corresponde a ``value`` (0..1) en una mezcla."""
    total = sum(mix.values()) or 1.0
    run = 0.0
    for species, weight in sorted(mix.items()):
        run += weight / total
        if value < run:
            return species
    return max(mix, key=mix.get)
