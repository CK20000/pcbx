"""
pcbx/ext/make_manifest.py - write MANIFEST.json: size and SHA-256 of every file of the programs in pcbx/ext
(BUILDER-B). pcbx's own papers at the top of the folder - LICENSES.md, ROUTER_SURVEY.md, this file - are not
pinned: they are written here, not downloaded.

    .venv\\Scripts\\python.exe pcbx\\ext\\make_manifest.py            rewrite MANIFEST.json and print the totals
    .venv\\Scripts\\python.exe pcbx\\ext\\make_manifest.py --check    compare the folder with MANIFEST.json, exit 1 on a difference

The external routers are programs pcbx did not write. The manifest lets the owner (and pcbx/tests/
test_backend_programs.py) see that what runs is what was downloaded: LICENSES.md names the download of each
program with its own SHA-256; this file pins every file that was unpacked from it. Run it after replacing a
program with a newer version, then update LICENSES.md by hand.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "MANIFEST.json"
SKIP_NAMES = {"MANIFEST.json"}
SKIP_PARTS = {"__pycache__"}


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan() -> dict:
    """{"files": {relative path: {"size", "sha256"}}, "folders": {top folder: {"files", "bytes"}}}"""
    files, folders = {}, {}
    for path in sorted(HERE.rglob("*")):
        if not path.is_file() or path.name in SKIP_NAMES or SKIP_PARTS & set(path.parts):
            continue
        relative = path.relative_to(HERE).as_posix()
        if "/" not in relative:
            continue                                         # pcbx's own papers, not a program
        size = path.stat().st_size
        files[relative] = {"size": size, "sha256": sha256_of(path)}
        top = relative.split("/")[0]
        entry = folders.setdefault(top, {"files": 0, "bytes": 0})
        entry["files"] += 1
        entry["bytes"] += size
    return {"schema": 1, "folders": folders, "files": files}


def differences(stored: dict, found: dict) -> list:
    """What differs between a stored manifest and the folder: ["missing x", "changed y", "not listed z"]."""
    out = []
    for name, entry in stored.get("files", {}).items():
        if name not in found["files"]:
            out.append(f"missing {name}")
        elif found["files"][name] != entry:
            out.append(f"changed {name}")
    out += [f"not listed {name}" for name in found["files"] if name not in stored.get("files", {})]
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    found = scan()
    if "--check" in argv:
        stored = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.is_file() else {}
        problems = differences(stored, found)
        for line in problems[:40]:
            print(line)
        print(f"{len(found['files'])} files, {len(problems)} difference(s)")
        return 1 if problems else 0
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(found, handle, indent=1, sort_keys=True)
        handle.write("\n")
    for top, entry in sorted(found["folders"].items()):
        print(f"{top:22s} {entry['files']:4d} files {entry['bytes'] / 1e6:8.2f} MB")
    print(f"total {len(found['files'])} files, {sum(e['bytes'] for e in found['folders'].values()) / 1e6:.2f} MB -> {MANIFEST.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
