English | [Español](README.es.md)

# kimodo-r15-animations

A small pipeline that turns text prompts into **Roblox R15 keyframe animations** using NVIDIA's Kimodo text-to-motion model. Prompts go in as plain sentences, motion comes out as a Kimodo `.npz`, and a converter maps the 77-bone SOMA skeleton onto the R15 rig so Roblox Studio can play the result.

> **Documentation repo.** This publishes my scripts, prompts and bone mapping. It contains **no Kimodo code and no model weights**. Kimodo is NVIDIA's project, distributed under its own license terms; see its upstream repository for the exact terms before you use or redistribute its output.

## Why

Hand-keying animation for a small game is slow. Text-to-motion gets a usable first pass in seconds, but its skeleton is not Roblox's. The interesting part of this project is the **retargeting and the review loop**, not the prompts:

- A bone map from SOMA to R15 (`rigs/soma_to_r15.json`).
- A converter that writes per-bone CFrames as R15 keyframes (`scripts/npz_to_r15.py`).
- A Studio import script that builds a `KeyframeSequence` from the JSON (`scripts/import_r15.lua`).
- Prompt files written to the rules of Roblox's Prompt-to-Animation feature (one action per sentence, a clear final pose, explicit `in place` or `loop`).

## Architecture

```mermaid
flowchart LR
  P[prompts/*.txt] --> G[scripts/generate.py]
  G -->|backend hf| HF[(Hugging Face Space nvidia/Kimodo)]
  G -->|backend scenario| SC[(Scenario API)]
  HF --> NPZ[out/name.npz]
  SC --> NPZ
  NPZ --> C[scripts/npz_to_r15.py]
  M[rigs/soma_to_r15.json] --> C
  C --> J[out/name.r15.json]
  J --> L[scripts/import_r15.lua]
  L --> S[Roblox Studio: KeyframeSequence]
  PA[scripts/make_anime_animations.py] -. procedural clips, no model .-> J
```

The generation step is the only part that needs a model. Everything after it is local and deterministic.

## Requirements

- Python 3 with `numpy`. The HTTP backend uses only the standard library.
- A Hugging Face token (for the default backend) **or** a Scenario API key pair (for the paid backend).
- Roblox Studio to import the JSON.
- A local GPU is **not** required when you use a hosted backend. Running Kimodo locally needs an NVIDIA GPU with CUDA.

## Running it

```bash
cp .env.example .env            # then fill in your own values; never commit .env
python scripts/generate.py prompts/run_stop.txt --name run_stop --duration 8
python scripts/npz_to_r15.py out/run_stop.npz --out out/run_stop.r15.json
```

Duration rules used in the prompts folder: 1 to 10 seconds per action; roughly 8 for a run and stop, 4 for a jump, 5 for sit-to-stand, 3 to 5 for held poses.

Useful flags for `generate.py`: `--backend hf|scenario`, `--model`, `--seed`, `--num-samples`, `--dry-run` (scenario backend: asks the API for the cost without creating a job).

### Import into Roblox Studio

1. Put `out/<name>.r15.json` where your Studio script can read it, or paste its content into a Command Bar snippet.
2. Run `scripts/import_r15.lua`. It builds a `KeyframeSequence` and an `Animation` on an R15 rig.
3. Check foot contact, root motion and loop seams before publishing.

## Configuration and secrets

All secrets are read from environment variables. The `.env.example` file lists only the names:

| Variable | Used by |
|---|---|
| `KIMODO_BACKEND`, `KIMODO_MODEL` | Backend and model selection |
| `HF_TOKEN` | Hugging Face backend |
| `SCENARIO_SDK_API_KEY`, `SCENARIO_SDK_API_SECRET` | Scenario backend (HTTP Basic auth) |
| `TEXT_ENCODER_DEVICE` | Local Kimodo runs (for example `cpu` to save VRAM) |

`.gitignore` excludes `.env`, `out/*` (except `.gitkeep`) and `*.npz`.

## Limitations

- **R15 only.** The converter targets the standard R15 rig. R6 rigs are not covered.
- **Humanoids only.** Custom or non-humanoid rigs need retargeting from R15.
- **Check the output.** Generated motion can slide feet, drift the root or seam badly at loop points. Review each clip in Studio.
- **Paid backend.** The Scenario backend consumes credits. Use `--dry-run` first.

## Repository layout

```
prompts/                 one .txt per animation
rigs/soma_to_r15.json    SOMA -> R15 bone mapping
scripts/generate.py      prompt -> NPZ (hf or scenario backend)
scripts/npz_to_r15.py    NPZ -> R15 keyframes (JSON)
scripts/import_r15.lua   JSON -> KeyframeSequence in Studio
scripts/make_anime_animations.py  procedural R15 clips (no model needed)
out/                     generated output (ignored)
```

## License

The code in this repository is AGPL-3.0. See [LICENSE](LICENSE). Kimodo and its model weights are third-party and follow their own license; this repository does not include them.
