# Bibliotecas incluidas

La interfaz web usa estas bibliotecas de terceros. Van copiadas aquí, sin cambios, tal como se publican
en el registro de npm, para que la interfaz funcione sin depender de una CDN.

| Carpeta    | Biblioteca | Versión | Licencia     | Origen                                 |
|------------|------------|---------|--------------|----------------------------------------|
| `leaflet/` | Leaflet    | 1.9.4   | BSD 2-Clause | paquete npm `leaflet@1.9.4`, `dist/`   |
| `three/`   | three.js   | 0.160.0 | MIT          | paquete npm `three@0.160.0`            |

De three.js solo se incluye lo que la interfaz importa, más lo que esos archivos importan a su vez (todo con licencia MIT):

- `build/three.module.min.js`
- `examples/jsm/loaders/GLTFLoader.js`, `examples/jsm/utils/BufferGeometryUtils.js`
- `examples/jsm/controls/OrbitControls.js`
- `examples/jsm/objects/Sky.js`: cielo físico (Preetham)
- `examples/jsm/postprocessing/`: `EffectComposer.js`, `Pass.js`, `RenderPass.js`, `ShaderPass.js`, `MaskPass.js`,
  `GTAOPass.js` (oclusión ambiental), `UnrealBloomPass.js`, `OutputPass.js`, `SMAAPass.js`
- `examples/jsm/shaders/`: `CopyShader.js`, `GTAOShader.js`, `PoissonDenoiseShader.js`, `LuminosityHighPassShader.js`,
  `OutputShader.js`, `SMAAShader.js`
- `examples/jsm/math/SimplexNoise.js` (lo usa GTAOPass)

El texto de cada licencia está en el archivo `LICENSE` de su carpeta.

Para actualizar: `npm pack leaflet@X three@Y`, copiar los mismos archivos y cambiar esta tabla.
