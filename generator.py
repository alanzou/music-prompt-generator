import json
import re
from pathlib import Path


REQUIRED_FIELDS = ["genre_tags", "bpm", "style_prompt"]

DEFAULTS = {
    "title": "Untitled",
    "genre_tags": "pop",
    "mood": "neutral",
    "instruments": "",
    "bpm": 120,
    "key": "C major",
    "time_signature": "4/4",
    "has_vocals": True,
    "vocal_type": None,
    "energy": "medium",
    "song_structure": ["verse", "chorus", "verse", "chorus"],
    "duration_seconds": 120,
    "lyrics": "[Verse 1]\n\n\n[Chorus]\n",
    "style_prompt": "pop",
}


def generate_prompt(
    raw_response: str,
    metadata: dict,
    output_dir: str = "./prompts",
) -> str:
    analysis = _parse_response(raw_response)
    ace_prompt = _build_ace_step_prompt(analysis, metadata)

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    filename = _sanitize_filename(ace_prompt.get("title", "untitled"))
    filepath = output_path / f"{filename}.json"

    counter = 1
    while filepath.exists():
        filepath = output_path / f"{filename}_{counter}.json"
        counter += 1

    filepath.write_text(json.dumps(ace_prompt, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(filepath)


def _parse_response(raw: str) -> dict:
    cleaned = _strip_markdown_fences(raw)

    json_match = re.search(r'\{[\s\S]*\}', cleaned)
    if not json_match:
        raise ValueError("No JSON object found in Gemini response")

    raw_json = json_match.group()

    try:
        data = json.loads(raw_json, strict=False)
    except json.JSONDecodeError:
        pass
    else:
        return _apply_defaults(data)

    try:
        data = json.loads(_escape_json_newlines(raw_json))
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in response: {e}")

    return _apply_defaults(data)


def _escape_json_newlines(raw: str) -> str:
    in_string = False
    escaped = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == '"' and (i == 0 or raw[i - 1] != '\\'):
            in_string = not in_string
            escaped.append(ch)
        elif in_string and ch == '\n':
            escaped.append('\\n')
        elif in_string and ch == '\r':
            escaped.append('\\r')
        elif in_string and ch == '\t':
            escaped.append('\\t')
        else:
            escaped.append(ch)
        i += 1
    return ''.join(escaped)


def _strip_markdown_fences(text: str) -> str:
    text = re.sub(r'```json\s*', '', text)
    text = re.sub(r'```\s*$', '', text, flags=re.MULTILINE)
    return text.strip()


def _apply_defaults(data: dict) -> dict:
    result = dict(DEFAULTS)
    result.update({k: v for k, v in data.items() if v is not None})

    if isinstance(result.get("bpm"), str):
        try:
            result["bpm"] = int(float(result["bpm"]))
        except (ValueError, TypeError):
            result["bpm"] = DEFAULTS["bpm"]

    result["bpm"] = max(60, min(200, result["bpm"]))

    if isinstance(result.get("duration_seconds"), str):
        try:
            result["duration_seconds"] = int(float(result["duration_seconds"]))
        except (ValueError, TypeError):
            result["duration_seconds"] = DEFAULTS["duration_seconds"]

    return result


def _build_ace_step_prompt(analysis: dict, metadata: dict) -> dict:
    is_instrumental = not analysis.get("has_vocals", True)

    return {
        "title": analysis.get("title", metadata.get("title", "Untitled")),
        "lyrics": "[Instrumental]" if is_instrumental else analysis.get("lyrics", ""),
        "style_prompt": analysis.get("style_prompt", analysis.get("genre_tags", "pop")),
        "bpm": analysis["bpm"],
        "key": analysis.get("key", "C major"),
        "time_signature": analysis.get("time_signature", "4/4"),
        "duration": min(analysis.get("duration_seconds", 120), 240),
        "instrumental": is_instrumental,
        "source_url": metadata.get("url", ""),
        "source_title": metadata.get("title", ""),
        "analysis": {
            "genre_tags": analysis.get("genre_tags", ""),
            "mood": analysis.get("mood", ""),
            "instruments": analysis.get("instruments", ""),
            "vocal_type": analysis.get("vocal_type"),
            "energy": analysis.get("energy", "medium"),
            "song_structure": analysis.get("song_structure", []),
        },
    }


def _sanitize_filename(name: str) -> str:
    sanitized = re.sub(r'[<>:"/\\|?*]', "_", name)
    return sanitized[:80].strip(". ")
