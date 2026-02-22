import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
SCRIPT_RELATIVE_PATH = "server/scripts/simple_generate.py"

ACESTEP_SEARCH_PATHS = [
    PROJECT_ROOT / "../ACE-Step-1.5",
    PROJECT_ROOT / "../../ACE-Step-1.5",
    Path.home() / "ACE-Step-1.5",
]


def run_generation(
    prompt_path: str,
    output_dir: str = "./output",
    acestep_path: str | None = None,
    timeout: int = 600,
    seed: int = -1,
    guidance_scale: float = 10.0,
    infer_steps: int = 8,
) -> dict:
    prompt_file = Path(prompt_path)
    if not prompt_file.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_file}")

    prompt_data = json.loads(prompt_file.read_text(encoding="utf-8"))
    acestep_dir = _resolve_acestep_path(acestep_path)
    python_path = _resolve_python_path(acestep_dir)
    script_path = _find_generate_script(acestep_dir)

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    cli_args = _build_cli_args(
        prompt_data, output_dir, seed, guidance_scale, infer_steps,
    )

    print(f"       ACE-Step: {acestep_dir}")
    print(f"       Python:   {python_path}")
    print(f"       Script:   {script_path}")

    return _invoke_generate(python_path, script_path, cli_args, acestep_dir, timeout)


def _resolve_acestep_path(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit).resolve()
        if p.exists():
            return p
        raise RuntimeError(f"ACESTEP_PATH does not exist: {p}")

    env_path = os.environ.get("ACESTEP_PATH")
    if env_path:
        p = Path(env_path).resolve()
        if p.exists():
            return p

    for candidate in ACESTEP_SEARCH_PATHS:
        resolved = candidate.resolve()
        if resolved.exists() and (resolved / "acestep").is_dir():
            return resolved

    tried = "\n  ".join(str(p.resolve()) for p in ACESTEP_SEARCH_PATHS)
    raise RuntimeError(
        f"ACE-Step not found. Set ACESTEP_PATH env var or use --acestep-path.\n"
        f"Searched:\n  {tried}"
    )


def _resolve_python_path(acestep_dir: Path) -> Path:
    env_python = os.environ.get("PYTHON_PATH")
    if env_python:
        p = Path(env_python)
        if p.exists():
            return p

    is_windows = sys.platform == "win32"
    exe = "python.exe" if is_windows else "python"

    portable = acestep_dir / "python_embeded" / exe
    if portable.exists():
        return portable

    for venv_name in ("env", ".venv", "venv"):
        if is_windows:
            venv_python = acestep_dir / venv_name / "Scripts" / exe
        else:
            venv_python = acestep_dir / venv_name / "bin" / "python"
        if venv_python.exists():
            return venv_python

    raise RuntimeError(
        f"No Python interpreter found in {acestep_dir}. "
        f"Checked: python_embeded/, env/, .venv/, venv/. "
        f"Run 'uv sync' inside ACE-Step to create the environment."
    )


def _find_generate_script(acestep_dir: Path) -> Path:
    ui_sibling = acestep_dir.parent / "ace-step-ui" / SCRIPT_RELATIVE_PATH
    if ui_sibling.exists():
        return ui_sibling

    local_copy = acestep_dir / "simple_generate.py"
    if local_copy.exists():
        return local_copy

    raise RuntimeError(
        f"simple_generate.py not found.\n"
        f"Expected at: {ui_sibling}\n"
        f"Or: {local_copy}"
    )


def _format_key_scale(key: str) -> str:
    """'Bb major' -> 'Bb Major'"""
    parts = key.strip().split()
    return " ".join(p.capitalize() for p in parts)


def _format_time_signature(ts: str) -> str:
    """'4/4' -> '4' (numerator only for ACE-Step CLI)"""
    return ts.split("/")[0].strip()


def _build_cli_args(
    data: dict,
    output_dir: str,
    seed: int,
    guidance_scale: float,
    infer_steps: int,
) -> list[str]:
    args = [
        "--prompt", data.get("style_prompt", "pop"),
        "--output-dir", output_dir,
        "--json",
        "--guidance-scale", str(guidance_scale),
        "--infer-steps", str(infer_steps),
        "--seed", str(seed),
    ]

    if data.get("lyrics"):
        args.extend(["--lyrics", data["lyrics"]])

    if data.get("instrumental"):
        args.append("--instrumental")

    duration = data.get("duration", 120)
    args.extend(["--duration", str(min(int(duration), 240))])

    bpm = data.get("bpm", 0)
    if bpm and bpm > 0:
        args.extend(["--bpm", str(int(bpm))])

    key = data.get("key", "")
    if key:
        args.extend(["--key-scale", _format_key_scale(key)])

    ts = data.get("time_signature", "")
    if ts:
        args.extend(["--time-signature", _format_time_signature(ts)])

    return args


def _invoke_generate(
    python_path: Path,
    script_path: Path,
    cli_args: list[str],
    cwd: Path,
    timeout: int,
) -> dict:
    env = {**os.environ, "ACESTEP_PATH": str(cwd)}

    proc = subprocess.Popen(
        [str(python_path), str(script_path), *cli_args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(cwd),
        env=env,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise TimeoutError(
            f"Generation timed out after {timeout}s. "
            f"Try reducing duration or increasing --timeout."
        )

    result = subprocess.CompletedProcess(
        proc.args, proc.returncode, stdout, stderr,
    )

    if result.returncode != 0:
        stderr = result.stderr.strip()
        if "CUDA out of memory" in stderr:
            raise RuntimeError(
                "GPU out of memory. Try reducing duration or closing other GPU processes."
            )
        raise RuntimeError(
            f"Generation failed (exit {result.returncode}):\n{stderr[-500:]}"
        )

    lines = result.stdout.strip().split("\n")
    json_line = next((l for l in reversed(lines) if l.startswith("{")), None)
    if not json_line:
        raise ValueError(
            f"No JSON output from simple_generate.py.\nstdout: {result.stdout[-300:]}"
        )

    return json.loads(json_line)
