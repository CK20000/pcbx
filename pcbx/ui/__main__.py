"""python -m pcbx.ui <board.kicad_pcb> [--port N] [--theme light|dark] [--browser]: the page's server; prints ONE JSON line."""
import argparse
import json
import sys
import webbrowser

from .server import serve


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="pcbx.ui")
    parser.add_argument("board")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--theme", default="")
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args(argv)

    def ready(url, state):
        print(json.dumps({"url": url, "board": str(state.board)}), flush=True)
        if args.browser:
            webbrowser.open(url)

    serve(args.board, port=args.port, theme=args.theme, ready=ready)
    return 0


if __name__ == "__main__":
    sys.exit(main())
