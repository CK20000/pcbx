"""python -m pcbx.fanout <command> ... - the commands of pcbx.fanout.cli without pcbx's command line."""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
