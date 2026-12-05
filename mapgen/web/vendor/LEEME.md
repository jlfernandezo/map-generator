# Bibliotecas incluidas

La interfaz web usa estas bibliotecas de terceros. Van copiadas aquí, sin cambios, tal como se publican
en el registro de npm, para que la interfaz funcione sin depender de una CDN.

| Carpeta    | Biblioteca | Versión | Licencia     | Origen                                 |
|------------|------------|---------|--------------|----------------------------------------|
| `leaflet/` | Leaflet    | 1.9.4   | BSD 2-Clause | paquete npm `leaflet@1.9.4`, `dist/`   |
| `three/`   | three.js   | 0.160.0 | MIT          | paquete npm `three@0.160.0`            |

De three.js solo se incluye lo que la interfaz importa: `build/three.module.min.js`,
`examples/jsm/loaders/GLTFLoader.js`, `examples/jsm/controls/OrbitControls.js` y
`examples/jsm/utils/BufferGeometryUtils.js` (lo usa GLTFLoader). El texto de cada licencia está en el
archivo `LICENSE` de su carpeta.

Para actualizar: `npm pack leaflet@X three@Y`, copiar los mismos archivos y cambiar esta tabla.
