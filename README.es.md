[English](README.md) | Español

# kimodo-r15-animations

Pipeline pequeño que convierte prompts de texto en **animaciones de keyframes R15 para Roblox**, usando el modelo text-to-motion Kimodo de NVIDIA. El prompt entra como una frase, el movimiento sale como un `.npz` de Kimodo, y un conversor lo mapea del esqueleto SOMA de 77 huesos al rig R15 para que Roblox Studio lo reproduzca.

> **Repo de documentación.** Publica mis scripts, prompts y mapeo de huesos. **No contiene código de Kimodo ni pesos del modelo.** Kimodo es un proyecto de NVIDIA y se distribuye con sus propios términos de licencia; consulta su repositorio upstream para los términos exactos antes de usar o redistribuir su salida.

## Por qué

Animar a mano para un juego pequeño es lento. El text-to-motion da un primer borrador usable en segundos, pero su esqueleto no es el de Roblox. La parte interesante de este proyecto es el **retargeting y el ciclo de revisión**, no los prompts:

- Un mapa de huesos de SOMA a R15 (`rigs/soma_to_r15.json`).
- Un conversor que escribe CFrames por hueso como keyframes R15 (`scripts/npz_to_r15.py`).
- Un script de importación en Studio que construye un `KeyframeSequence` desde el JSON (`scripts/import_r15.lua`).
- Prompts escritos según las reglas de la función Prompt-to-Animation de Roblox (una acción por frase, una pose final clara, `in place` o `loop` explícitos).

## Arquitectura

```mermaid
flowchart LR
  P[prompts/*.txt] --> G[scripts/generate.py]
  G -->|backend hf| HF[(Space de Hugging Face nvidia/Kimodo)]
  G -->|backend scenario| SC[(API de Scenario)]
  HF --> NPZ[out/name.npz]
  SC --> NPZ
  NPZ --> C[scripts/npz_to_r15.py]
  M[rigs/soma_to_r15.json] --> C
  C --> J[out/name.r15.json]
  J --> L[scripts/import_r15.lua]
  L --> S[Roblox Studio: KeyframeSequence]
  PA[scripts/make_anime_animations.py] -. clips procedurales, sin modelo .-> J
```

Solo el paso de generación necesita un modelo. Todo lo que viene después es local y determinista.

## Requisitos

- Python 3 con `numpy`. El backend HTTP usa solo la biblioteca estándar.
- Un token de Hugging Face (backend por defecto) **o** un par de claves de la API de Scenario (backend de pago).
- Roblox Studio para importar el JSON.
- **No** hace falta GPU local si usas un backend alojado. Ejecutar Kimodo en local requiere una GPU NVIDIA con CUDA.

## Ejecutarlo

```bash
cp .env.example .env            # rellena tus propios valores; nunca subas .env
python scripts/generate.py prompts/run_stop.txt --name run_stop --duration 8
python scripts/npz_to_r15.py out/run_stop.npz --out out/run_stop.r15.json
```

Reglas de duración usadas en la carpeta de prompts: de 1 a 10 segundos por acción; unos 8 para correr y parar, 4 para saltar, 5 para levantarse de una silla, de 3 a 5 para poses sostenidas.

Flags útiles de `generate.py`: `--backend hf|scenario`, `--model`, `--seed`, `--num-samples`, `--dry-run` (backend scenario: pide a la API el coste sin crear un job).

### Importar en Roblox Studio

1. Deja `out/<name>.r15.json` donde tu script de Studio pueda leerlo, o pega su contenido en un fragmento de la Command Bar.
2. Ejecuta `scripts/import_r15.lua`. Construye un `KeyframeSequence` y una `Animation` sobre un rig R15.
3. Revisa el contacto de los pies, el movimiento del root y las costuras del loop antes de publicar.

## Configuración y secretos

Todos los secretos se leen de variables de entorno. El fichero `.env.example` lista solo los nombres:

| Variable | Usada por |
|---|---|
| `KIMODO_BACKEND`, `KIMODO_MODEL` | Selección de backend y modelo |
| `HF_TOKEN` | Backend de Hugging Face |
| `SCENARIO_SDK_API_KEY`, `SCENARIO_SDK_API_SECRET` | Backend de Scenario (autenticación HTTP Basic) |
| `TEXT_ENCODER_DEVICE` | Ejecuciones locales de Kimodo (por ejemplo `cpu` para ahorrar VRAM) |

`.gitignore` excluye `.env`, `out/*` (salvo `.gitkeep`) y `*.npz`.

## Limitaciones

- **Solo R15.** El conversor apunta al rig R15 estándar. Los rigs R6 no están cubiertos.
- **Solo humanoides.** Los rigs personalizados o no humanoides necesitan retargeting desde R15.
- **Revisa la salida.** El movimiento generado puede deslizar los pies, desplazar el root o cerrar mal el loop. Revisa cada clip en Studio.
- **Backend de pago.** El backend de Scenario consume créditos. Usa `--dry-run` primero.

## Estructura del repositorio

```
prompts/                 un .txt por animación
rigs/soma_to_r15.json    mapeo de huesos SOMA -> R15
scripts/generate.py      prompt -> NPZ (backend hf o scenario)
scripts/npz_to_r15.py    NPZ -> keyframes R15 (JSON)
scripts/import_r15.lua   JSON -> KeyframeSequence en Studio
scripts/make_anime_animations.py  clips R15 procedurales (sin modelo)
out/                     salida generada (ignorada)
```

## Licencia

El código de este repositorio es AGPL-3.0. Ver [LICENSE](LICENSE). Kimodo y sus pesos son de terceros y siguen su propia licencia; este repositorio no los incluye.
