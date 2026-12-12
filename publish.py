#!/usr/bin/env python3
import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from magnetizer.pull import pull
from magnetizer.source_publisher import publish_source, run_publish_build

_BUILD_SCRIPT = Path(__file__).parent / "build.py"


def main():
    parser = argparse.ArgumentParser(
        prog="publish.py",
        description=(
            "Pull from origin main (fast-forward only), build the project locally "
            "as a sanity check (stopping if it fails or has warnings), then "
            "commit and push any "
            "changes in the current directory to origin main. This publishes the "
            "project's own source, not dist/ (the generated output), which this "
            "script never touches."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Publish even if the build has warnings (a failed build still stops it).",
    )
    parser.add_argument(
        "message",
        nargs="?",
        metavar="MESSAGE",
        help="Commit message (default: 'Update {timestamp}').",
    )
    args = parser.parse_args()

    try:
        pulled = pull(Path.cwd())
    except RuntimeError as e:
        print(f"  {e}", file=sys.stderr)
        print("Pull failed — not publishing.", file=sys.stderr)
        sys.exit(1)
    if pulled:
        print(f"Pulled {pulled} commit{'s' if pulled != 1 else ''}.")

    try:
        build_status = run_publish_build(_BUILD_SCRIPT, Path.cwd(), allow_warnings=args.force)
    except RuntimeError as e:
        print(f"  {e}", file=sys.stderr)
        sys.exit(1)
    if build_status == "warnings":
        print(
            "Build has warnings — not publishing. Fix them, or use --force to publish anyway.",
            file=sys.stderr,
        )
        sys.exit(1)
    if build_status != "ok":
        print("Build failed — not publishing.", file=sys.stderr)
        sys.exit(1)

    message = args.message or f"Update {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    try:
        published = publish_source(Path.cwd(), message)
    except RuntimeError as e:
        print(f"  {e}", file=sys.stderr)
        sys.exit(1)

    if published:
        print(f"Published: {message}")
    else:
        print("Nothing to publish — no changes to commit.")


if __name__ == "__main__":
    main()
