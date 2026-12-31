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

## Créditos de muestras (Don-Key Piano)
- **Studio Grand C5:** [Accurate-Salamander V6+](https://www.ir.isas.jaxa.jp/~cyamauch/AccurateSalamander/) (Chisato Yamauchi / Hiroharu Narikawa) y [Salamander Grand Piano V3](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html#SalamanderGrandPiano) (Alexander Holm / FreePats) — **CC-BY 3.0**.
- **Kawai Upright KW:** [Upright Piano KW](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html#UprightKW) (Gonzalo & Roberto / FreePats) — **CC0 1.0**.
- **Concert Grand D:** [The bitKlavier Grand](https://bitklavier.com/the-bitklavier-grand/) (Dan Trueman / Princeton University) — **CC-BY 4.0** *(descarga opcional, alto consumo de RAM)*.

## Licencia
GNU General Public License v3.0 ([`LICENSE`](LICENSE)).
