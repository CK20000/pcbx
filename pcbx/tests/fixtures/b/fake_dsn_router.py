"""A stand-in for an external Specctra router, for the tests of the backend flow (BUILDER-B).

    python fake_dsn_router.py <prepared.ses | -> <target.ses> [exit code] [seconds to sleep] [marker file]

Copies the prepared session to where a router would write its own ("-": writes nothing), optionally waits (to
test the hard time limit) and leaves a marker file with its arguments and environment folders, so that a test
can see what it was given. Knows nothing about boards: what it "routes" is whatever the test prepared.
"""
import json
import os
import shutil
import sys
import time


def main() -> int:
    prepared, target = sys.argv[1], sys.argv[2]
    code = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    wait = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
    marker = sys.argv[5] if len(sys.argv) > 5 else ""
    if marker:
        with open(marker, "w", encoding="utf-8") as handle:
            json.dump({"argv": sys.argv[1:], "cwd": os.getcwd(),
                       "env": {name: os.environ.get(name, "") for name in
                               ("TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HTTP_PROXY", "HTTPS_PROXY")}},
                      handle)
    print("fake router: started", flush=True)
    if wait:
        time.sleep(wait)
    if prepared != "-":
        shutil.copyfile(prepared, target)
        print(f"fake router: wrote {os.path.basename(target)}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
