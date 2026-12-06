"""python -m pcbx rules | route | place | all | check <project.kicad_pro>   (see pcbx/cli.py)"""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
