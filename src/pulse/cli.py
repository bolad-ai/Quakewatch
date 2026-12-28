import argparse
import asyncio
import sys
from pathlib import Path

from .client import FetchError
from .report import to_markdown
from .web import fetch_window, serve


async def run(window: str, output: Path) -> None:
    quakes, skipped = await fetch_window(window)
    output.write_text(to_markdown(quakes, skipped), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(prog="quakewatch", description="Summarise recent earthquakes")
    parser.add_argument("--window", choices=["hour", "day", "week"], default="day")
    parser.add_argument("--output", type=Path, default=Path("report.md"))
    parser.add_argument("--gui", action="store_true", help="Launch the local web dashboard")
    parser.add_argument("--port", type=int, default=8765, help="Port for --gui (default: 8765)")
    parser.add_argument(
        "--no-browser", action="store_true", help="Do not automatically open a browser with --gui"
    )
    args = parser.parse_args()
    if args.gui:
        try:
            serve(window=args.window, port=args.port, open_browser=not args.no_browser)
        except OSError as exc:
            sys.exit(f"error: {exc}")
        return
    try:
        asyncio.run(run(args.window, args.output))
    except (FetchError, OSError) as exc:
        sys.exit(f"error: {exc}")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
