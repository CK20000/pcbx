"""
pcbx.route.backends._worker - one backend call in a process of its own (BUILDER-B, task B-310; a helper).

    python -m pcbx.route.backends._worker <job.json>

`_best.py` starts it, so that a backend that hangs can be ended with everything it started (CASE-046). The job is a
JSON object with the arguments of `run()` - name, board_path, out_path, nets, protected, rules, layer_plan,
time_limit_s, log_path - and `result_path`, where the result dict is written as JSON. `module` names another
module than `pcbx.route.backends.<name>` (the stand-ins of the tests). The exit code is 0 when a result was
written, whatever it says.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
import traceback
from pathlib import Path


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    job = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    name = job["name"]
    os.environ["PCBX_BACKEND_NAME"] = name                   # a stand-in backend plays several parts by this name
    try:
        if job.get("module"):
            module = importlib.import_module(job["module"])
        else:
            from . import load
            module = load(name)
        result = module.run(job["board_path"], job["out_path"], job.get("nets"), job.get("protected") or [],
                            job.get("rules"), job.get("layer_plan"), float(job["time_limit_s"]), job.get("log_path"))
    except Exception as error:                               # the caller reads a result, not a traceback
        result = {"ok": False, "routed_nets": [], "failed_nets": [], "seconds": 0.0,
                  "notes": [f"{name} raised {type(error).__name__}: {str(error)[:300]}"],
                  "traceback": traceback.format_exc()[-1500:]}
    target = Path(job["result_path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
