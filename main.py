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
        help="Path to browser user data directory (default: .browser_profile/)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Max seconds to wait for Gemini response (default: 120)",
    )
    parser.add_argument(
        "--generate",
        action="store_true",
        help="Generate music via ACE-Step after creating the prompt",
    )
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Compare generated audio with original (implies --generate --keep-audio)",
    )
    parser.add_argument(
        "--acestep-path",
        default=None,
        help="Path to ACE-Step installation (default: auto-detect)",
    )
    parser.add_argument(
        "--output-audio",
        default="./output",
        help="Output directory for generated audio (default: ./output)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=-1,
        help="Random seed for ACE-Step generation (-1 for random)",
    )

    args = parser.parse_args()

    if args.compare:
        args.generate = True
        args.keep_audio = True

    if not validate_youtube_url(args.url):
        print(f"Error: Invalid YouTube URL: {args.url}", file=sys.stderr)
        sys.exit(1)

    total_steps = 3 + (1 if args.generate else 0) + (1 if args.compare else 0)
    step = 0
    tmp_dir = Path("./tmp")

    try:
        step += 1
        print(f"[{step}/{total_steps}] Downloading audio from YouTube...")
        metadata = download_audio(args.url, str(tmp_dir))
        print(f"       Downloaded: {metadata['title']} ({metadata['duration']}s)")

        step += 1
        print(f"[{step}/{total_steps}] Analyzing audio with Gemini...")
        raw_response = analyze_audio(
            metadata["file_path"],
            chrome_profile=args.chrome_profile,
            timeout=args.timeout,
        )
        print(f"       Analysis complete ({len(raw_response)} chars)")

        step += 1
        print(f"[{step}/{total_steps}] Generating ACE-Step prompt...")
        output_file = generate_prompt(raw_response, metadata, args.output)
        print(f"       Saved to: {output_file}")

        generated_audio = None
        if args.generate:
            from runner import run_generation

            step += 1
            print(f"[{step}/{total_steps}] Generating music via ACE-Step...")
            gen_result = run_generation(
                prompt_path=output_file,
                output_dir=args.output_audio,
                acestep_path=args.acestep_path,
                seed=args.seed,
            )
            if gen_result.get("audio_paths"):
                generated_audio = gen_result["audio_paths"][0]
                print(f"       Generated: {generated_audio} ({gen_result['elapsed_seconds']:.1f}s)")
            else:
                print("       Warning: No audio generated", file=sys.stderr)

        if args.compare and generated_audio:
            from comparator import compare_audio, save_report

            step += 1
            print(f"[{step}/{total_steps}] Comparing original vs generated...")
            report = compare_audio(metadata["file_path"], generated_audio)

            report_path = save_report(
                report,
                str(Path(args.output_audio) / "comparison_report.json"),
            )
            print(f"       Overall similarity: {report['overall_similarity']:.2%}")
            print(f"       {report['interpretation']}")
            print(f"       Report: {report_path}")

        print(f"\nDone! Prompt saved to: {output_file}")
        if generated_audio:
            print(f"      Generated audio: {generated_audio}")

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
