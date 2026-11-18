"""Generate a Kimodo motion NPZ from a prompt file or an inline prompt."""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT / "prompts"
OUT_DIR = ROOT / "out"
ENV_FILE = ROOT / ".env"

BACKENDS = ("hf", "local", "scenario")
SPACE_ID = "nvidia/Kimodo"
SPACE_MODEL_ALIAS = "nvidia/Kimodo"
DEFAULT_MODEL = "Kimodo-SOMA-RP-v1.2"

SCENARIO_BASE = "https://api.cloud.scenario.com/v1"
SCENARIO_MODEL_ID = "model_nvidia-kimodo-text-to-motion"
SCENARIO_GENERATE_URL = f"{SCENARIO_BASE}/generate/custom/{SCENARIO_MODEL_ID}"
SCENARIO_HTTP_TIMEOUT = 30
SCENARIO_POLL_INTERVAL = 3
SCENARIO_POLL_TIMEOUT = 900
HTTP_DRY_RUN = 269


def load_env():
    if not ENV_FILE.is_file():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def read_prompt(prompt_file, inline):
    if prompt_file and inline:
        raise ValueError("Pass either a prompt file or --prompt, not both.")
    if prompt_file:
        raw = Path(prompt_file).expanduser()
        candidates = [raw] if raw.is_file() or raw.suffix else [
            PROMPTS_DIR / f"{raw.name}.txt",
            raw,
        ]
        for candidate in candidates:
            if candidate.is_file():
                text = candidate.read_text(encoding="utf-8").strip()
                if not text:
                    raise ValueError(f"Prompt file {candidate} is empty.")
                return text, candidate
        raise FileNotFoundError(
            f"Prompt file not found: {prompt_file} (also tried {PROMPTS_DIR}/<name>.txt)"
        )
    if inline and inline.strip():
        return inline.strip(), None
    raise ValueError('Provide a prompt file (e.g. prompts/greeting.txt) or --prompt "a person jumps".')


def resolve_name(name, source):
    if name is None:
        name = source.stem if source else "motion"
    if name in {"", ".", ".."} or Path(name).name != name:
        raise ValueError(f"--name must be a plain filename stem, got {name!r}")
    return name


def generate_local(prompt, name, duration, model, seed, num_samples):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = OUT_DIR / name
    cmd = [
        sys.executable,
        "-m",
        "kimodo.scripts.generate",
        prompt,
        "--model",
        model,
        "--duration",
        str(duration),
        "--num_samples",
        str(num_samples),
        "--output",
        str(stem),
    ]
    if seed is not None:
        cmd.extend(["--seed", str(seed)])
    print("Running: " + " ".join(cmd))
    subprocess.run(cmd, check=True)
    target = Path(f"{stem}.npz")
    produced = [path for path in [target, *sorted(stem.glob("*.npz"))] if path.is_file()]
    if not produced:
        raise RuntimeError(f"Kimodo finished but wrote no NPZ under {stem}*")
    if produced[0].resolve() != target.resolve():
        shutil.copy2(produced[0], target)
    return target


def generate_hf(prompt, name, duration, model, seed, num_samples, token):
    """Generate through the HF Space; blocked until real endpoints are verified."""
    # TODO: confirm endpoint names with Client(SPACE_ID).view_api(return_format="dict")
    # before calling any of them. Unverified candidate names: "generate",
    # "generate_motion", "predict", "/generate", "/predict". None is callable
    # today: nvidia/Kimodo publicly serves a Viser demo (port 7860) and its
    # Gradio text-encoder is internal (port 9550), not exposed by the Space.
    candidates = ("generate", "generate_motion", "predict", "/generate", "/predict")
    auth = "HF_TOKEN is set" if token else "HF_TOKEN is not set"
    raise RuntimeError(
        f"backend 'hf' is not wired up: no Gradio endpoint could be verified for {SPACE_ID}.\n"
        f"gradio_client.Client({SPACE_ID!r}).view_api() fails with 'Could not get Gradio "
        "config' because the public Space serves the Viser demo (port 7860); its Gradio "
        "text-encoder stays internal on port 9550.\n"
        f"Candidate endpoint names (UNVERIFIED, never called): {', '.join(candidates)}. {auth}.\n"
        "Alternatives: run --backend local on a CUDA machine, use 'scenario' (--backend "
        "scenario) documented in README.md, or fill in generate_hf() once an endpoint is "
        "confirmed with view_api()."
    )


def scenario_headers():
    key = os.getenv("SCENARIO_SDK_API_KEY")
    secret = os.getenv("SCENARIO_SDK_API_SECRET")
    if not key or not secret:
        raise RuntimeError(
            "backend 'scenario' needs SCENARIO_SDK_API_KEY and SCENARIO_SDK_API_SECRET "
            "in the environment or .env (Scenario: Project Settings -> API Keys)."
        )
    token = base64.b64encode(f"{key}:{secret}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}", "Content-Type": "application/json"}


def scenario_request(request, timeout=SCENARIO_HTTP_TIMEOUT):
    """Return (status, body_bytes); turn transport errors into actionable messages."""
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except HTTPError as exc:
        return exc.code, exc.read()
    except URLError as exc:
        raise RuntimeError(f"Scenario network error: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError(
            f"Scenario request timed out after {timeout}s: {getattr(request, 'full_url', request)}"
        ) from exc


def scenario_error(status, body):
    detail = ""
    try:
        data = json.loads(body)
        if isinstance(data, dict):
            detail = str(data.get("reason") or data.get("message") or "")
    except (ValueError, UnicodeDecodeError):
        detail = body.decode("utf-8", "replace")[:300]
    hints = {
        400: "invalid request payload",
        401: "bad API key/secret (check SCENARIO_SDK_API_KEY / SCENARIO_SDK_API_SECRET)",
        403: "key lacks permission for this model",
        404: "model id not found",
        429: "rate limited (back off and retry)",
        500: "Scenario server error (safe to retry)",
    }
    msg = f"Scenario HTTP {status}"
    if status in hints:
        msg += f" ({hints[status]})"
    if detail:
        msg += f": {detail}"
    return msg


def scenario_json(request):
    status, body = scenario_request(request)
    if status != 200:
        raise RuntimeError(scenario_error(status, body))
    try:
        return json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Scenario returned invalid JSON: {body[:300]!r}") from exc


def scenario_wait_for_job(job_id, headers):
    url = f"{SCENARIO_BASE}/jobs/{quote(str(job_id), safe='')}"
    deadline = time.monotonic() + SCENARIO_POLL_TIMEOUT
    last_status = None
    while True:
        data = scenario_json(Request(url, headers=headers, method="GET"))
        job = data.get("job") if isinstance(data, dict) else None
        if not isinstance(job, dict):
            job = data if isinstance(data, dict) else {}
        last_status = job.get("status")
        if last_status == "success":
            return job
        if last_status in ("failure", "canceled"):
            raise RuntimeError(f"Scenario job {job_id} ended with status '{last_status}'")
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"Timed out after {SCENARIO_POLL_TIMEOUT}s waiting for Scenario job "
                f"{job_id} (last status: {last_status!r})"
            )
        time.sleep(SCENARIO_POLL_INTERVAL)


def scenario_download_npz(job, headers, name):
    asset_ids = (job.get("metadata") or {}).get("assetIds") or []
    if not asset_ids:
        raise RuntimeError("Scenario job succeeded but returned no metadata.assetIds")

    def rank(asset_id):
        text = " ".join(
            str(asset.get(k, "")) for k in ("name", "key", "fileName", "filename", "mimeType", "format", "type")
        ).lower()
        return 0 if ".npz" in text or "npz" in text else 1

    candidates = []
    for asset_id in asset_ids:
        data = scenario_json(
            Request(
                f"{SCENARIO_BASE}/assets/{quote(str(asset_id), safe='')}",
                headers=headers,
                method="GET",
            )
        )
        asset = data.get("asset") if isinstance(data, dict) else None
        if not isinstance(asset, dict):
            asset = data if isinstance(data, dict) else {}
        url = asset.get("url")
        if not url:
            continue
        candidates.append((rank(asset), str(asset_id), str(url)))
    candidates.sort()

    errors = []
    for _, asset_id, url in candidates:
        status, body = scenario_request(Request(url, method="GET"))
        if status != 200:
            errors.append(f"asset {asset_id}: download HTTP {status}")
            continue
        if not body.startswith(b"PK"):
            errors.append(f"asset {asset_id}: not an NPZ (expected ZIP magic)")
            continue
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        target = OUT_DIR / f"{name}.npz"
        target.write_bytes(body)
        return target
    raise RuntimeError("No NPZ asset could be downloaded: " + "; ".join(errors))


def generate_scenario(prompt, name, duration, model, seed, num_samples, dry_run):
    """Generate via Scenario's Kimodo model and download the resulting NPZ."""
    if not 1 <= duration <= 10:
        raise ValueError("Scenario '--duration' must be between 1 and 10 seconds per prompt")
    if not 1 <= num_samples <= 4:
        raise ValueError("Scenario '--num-samples' (numOutputs) must be between 1 and 4")
    headers = scenario_headers()
    body = {"prompts": [prompt], "durations": [duration]}
    if seed is not None:
        body["seed"] = seed
    if num_samples > 1:
        body["numOutputs"] = num_samples
    url = SCENARIO_GENERATE_URL + ("?dryRun=true" if dry_run else "")
    request = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    status, raw = scenario_request(request)
    if status == HTTP_DRY_RUN:
        try:
            cost = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            cost = {}
        print(f"Dry run: estimated cost {cost.get('creativeUnitsCost', '?')} creative units; "
              "no job started and no credits spent.")
        if cost.get("costDetails") is not None:
            print("Cost details: " + json.dumps(cost["costDetails"], ensure_ascii=False))
        return None
    if status != 200:
        raise RuntimeError(scenario_error(status, raw))
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Scenario returned invalid JSON: {raw[:300]!r}") from exc
    job = payload.get("job") if isinstance(payload, dict) else None
    if not isinstance(job, dict):
        job = payload if isinstance(payload, dict) else {}
    job_id = job.get("jobId")
    if not job_id:
        raise RuntimeError(f"Scenario response has no job.jobId: {raw[:300]!r}")
    print(f"Scenario job {job_id} submitted; polling for completion...")
    job = scenario_wait_for_job(job_id, headers)
    return scenario_download_npz(job, headers, name)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python scripts/generate.py prompts/greeting.txt --name greeting --duration 4\n"
            "  python scripts/generate.py --prompt 'a person jumps' --name jump --backend local\n"
            "  python scripts/generate.py prompts/run_stop.txt --name run_stop --backend scenario\n"
            "  python scripts/generate.py prompts/run_stop.txt --backend scenario --dry-run\n"
            "environment: HF_TOKEN, SCENARIO_SDK_API_KEY, SCENARIO_SDK_API_SECRET,\n"
            "KIMODO_BACKEND (hf|local|scenario), KIMODO_MODEL; also read from .env\n"
        ),
    )
    parser.add_argument("prompt_file", nargs="?", type=Path, help="prompt .txt file (e.g. prompts/greeting.txt)")
    parser.add_argument("--prompt", help="inline prompt text instead of a file")
    parser.add_argument("--name", help="output stem under out/ (default: prompt file stem or 'motion')")
    parser.add_argument("--duration", type=float, default=5.0, help="duration in seconds (default: 5)")
    parser.add_argument("--backend", choices=BACKENDS, default=None, help="backend (default: KIMODO_BACKEND or hf)")
    parser.add_argument("--model", default=None, help=f"model name (default: KIMODO_MODEL or {DEFAULT_MODEL})")
    parser.add_argument("--seed", type=int, default=None, help="random seed")
    parser.add_argument("--num-samples", type=int, default=1, help="number of variations (default: 1)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="scenario only: request a cost quote (?dryRun=true, HTTP 269) without starting a job",
    )
    args = parser.parse_args(argv)

    try:
        load_env()
        prompt, source = read_prompt(args.prompt_file, args.prompt)
        name = resolve_name(args.name, source)
        if not 0 < args.duration <= 10:
            raise ValueError("--duration must be > 0 and <= 10 seconds")
        if args.num_samples < 1:
            raise ValueError("--num-samples must be >= 1")
        backend = args.backend or os.getenv("KIMODO_BACKEND", "hf").strip().lower()
        if backend not in BACKENDS:
            raise ValueError(f"unknown backend {backend!r}; expected one of {', '.join(BACKENDS)}")
        model = (args.model or os.getenv("KIMODO_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        if backend == "local" and model == SPACE_MODEL_ALIAS:
            model = DEFAULT_MODEL
        if backend == "local":
            output = generate_local(prompt, name, args.duration, model, args.seed, args.num_samples)
        elif backend == "scenario":
            output = generate_scenario(
                prompt, name, args.duration, model, args.seed, args.num_samples, args.dry_run
            )
        else:
            output = generate_hf(
                prompt, name, args.duration, model, args.seed, args.num_samples,
                os.getenv("HF_TOKEN") or None,
            )
        if output is not None:
            print(f"Wrote {output} ({output.stat().st_size} bytes)")
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
