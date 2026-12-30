"""Command line: python -m mechstudio design <request.json> --out <dir>"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mechstudio")
    commands = parser.add_subparsers(dest="command", required=True)
    design = commands.add_parser("design", help="search base designs and export the best one")
    design.add_argument("request")
    design.add_argument("--out", default="out")
    design.add_argument("--time-limit", type=float, default=600)
    design.add_argument("--max-candidates", type=int, default=48)
    serve = commands.add_parser("serve", help="start the local user interface")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--open", action="store_true", help="open the browser once the server is listening")
    args = parser.parse_args(argv)

    if args.command == "serve":
        from .app.server import serve as run
        run(args.port, args.open)
        return 0

    from .jobs.runner import run_job
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    state = run_job(request, Path(args.out), time_limit=args.time_limit,
                    max_candidates=args.max_candidates, log=print)
    print(state["message"])
    return 0 if state["best"] else 2


if __name__ == "__main__":
    sys.exit(main())
