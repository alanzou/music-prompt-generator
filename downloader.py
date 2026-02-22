import json
import re
import shutil
import subprocess
from pathlib import Path


def validate_youtube_url(url: str) -> bool:
    pattern = r"(https?://)?(www\.)?(youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)[\w-]+"
    return bool(re.match(pattern, url))


def download_audio(url: str, output_dir: str = "./tmp") -> dict:
    if not validate_youtube_url(url):
        raise ValueError(f"Invalid YouTube URL: {url}")

    if not shutil.which("yt-dlp"):
        raise RuntimeError("yt-dlp not found. Install it: pip install yt-dlp")

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    info = _fetch_metadata(url)
    title = _sanitize_filename(info.get("title", "unknown"))
    duration = info.get("duration", 0)

    audio_file = output_path / f"{title}.mp3"
    _extract_audio(url, str(audio_file))

    if not audio_file.exists():
        raise RuntimeError(f"Download failed: {audio_file} not created")

    return {
        "file_path": str(audio_file),
        "title": info.get("title", "Unknown"),
        "duration": duration,
        "url": url,
    }


def _fetch_metadata(url: str) -> dict:
    result = subprocess.run(
        ["yt-dlp", "--dump-json", "--no-download", url],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to fetch metadata: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _extract_audio(url: str, output_file: str) -> None:
    result = subprocess.run(
        [
            "yt-dlp",
            "-x",
            "--audio-format", "mp3",
            "--audio-quality", "0",
            "-o", output_file,
            "--no-playlist",
            url,
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Audio extraction failed: {result.stderr.strip()}")


def _sanitize_filename(name: str) -> str:
    sanitized = re.sub(r'[<>:"/\\|?*]', "_", name)
    return sanitized[:100].strip(". ")
