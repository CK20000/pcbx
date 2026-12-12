"""python -m pcbx.tune <command> ... - the commands of pcbx.tune.cli without pcbx's command line."""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
