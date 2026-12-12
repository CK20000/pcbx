"""`python -m pcbx.nudge open <project> --net NET` - the commands of pcbx.nudge.cli on their own."""
import sys

from .cli import main

sys.exit(main())
