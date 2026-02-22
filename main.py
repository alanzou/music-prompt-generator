import argparse
import shutil
import sys
from pathlib import Path

from downloader import download_audio, validate_youtube_url
from analyzer import analyze_audio
from generator import generate_prompt


def cli():
    parser = argparse.ArgumentParser(
        description="Generate ACE-Step music prompts from YouTube audio"
    )
    parser.add_argument("url", help="YouTube video URL")
    parser.add_argument(
        "-o", "--output",
        default="./prompts",
        help="Output directory for generated JSON (default: ./prompts)",
    )
    parser.add_argument(
        "--keep-audio",
        action="store_true",
        help="Keep downloaded audio file after processing",
    )
    parser.add_argument(
        "--chrome-profile",
        default=None,
        help="Path to Chrome user data directory (default: system default)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Max seconds to wait for Gemini response (default: 120)",
    )

    args = parser.parse_args()

    if not validate_youtube_url(args.url):
        print(f"Error: Invalid YouTube URL: {args.url}", file=sys.stderr)
        sys.exit(1)

    tmp_dir = Path("./tmp")

    try:
        print("[1/3] Downloading audio from YouTube...")
        metadata = download_audio(args.url, str(tmp_dir))
        print(f"       Downloaded: {metadata['title']} ({metadata['duration']}s)")

        print("[2/3] Analyzing audio with Gemini...")
        raw_response = analyze_audio(
            metadata["file_path"],
            chrome_profile=args.chrome_profile,
            timeout=args.timeout,
        )
        print(f"       Analysis complete ({len(raw_response)} chars)")

        print("[3/3] Generating ACE-Step prompt...")
        output_file = generate_prompt(raw_response, metadata, args.output)
        print(f"       Saved to: {output_file}")

        print(f"\nDone! ACE-Step prompt saved to: {output_file}")

    except KeyboardInterrupt:
        print("\nAborted by user.")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        if not args.keep_audio and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    cli()
