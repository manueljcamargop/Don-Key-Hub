# Don-Key Hub

Instalador y actualizador central para la suite **Don-Key Audio** en **Windows x64** (C# / .NET).

## Arquitectura (estilo Adobe Creative Cloud)
1. **Servicio en segundo plano (`DonKeyUpdaterService`)**: se instala **una sola vez** con permisos de administrador. Luego instala y actualiza plugins en `C:\Program Files\Common Files\VST3\` sin volver a pedir clave.
   - Solo acepta descargas desde `https://github.com/manueljcamargop/*`.
   - Verifica el hash **SHA-256** antes de instalar.
   - Solo escribe en rutas propias de Don-Key Audio.
2. **Interfaz de usuario (`Don-Key Hub`)**: corre como usuario estándar (sin admin), lee [`plugins-manifest.json`](plugins-manifest.json), detecta plugins instalados/desactualizados y envía órdenes al servicio por *Named Pipe* local.
3. **Firma digital**: compilación 100% en GitHub Actions y firma gratuita para proyectos *open source* vía [SignPath.io](https://signpath.io/).

## Plugins incluidos en v1
- **Don-Key EQ** (`manueljcamargop/OpenProEQ`) — Efecto
- **Don-Key Piano** (`manueljcamargop/Don-Key-Piano`) — Instrumento

## Licencia
GNU General Public License v3.0 ([`LICENSE`](LICENSE)).
