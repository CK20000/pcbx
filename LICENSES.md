# LICENSES - what pcbx uses and under which licence

Compiled by the coordinator. The external routers come from `pcbx/ext/LICENSES.md` (BUILDER-B, task B-302,
2026-12-01), which has the download addresses, sizes and SHA-256 of every archive; `pcbx/ext/MANIFEST.json` pins
every file kept (`.venv\Scripts\python.exe pcbx\ext\make_manifest.py --check`).

## External routers (programs in `pcbx/ext/`, started as separate processes on a copy of the board)

| Backend | Program and version | Licence | Source | What is kept |
|---|---|---|---|---|
| `freerouting` | Freerouting 2.6.0, native command-line build for Windows x64 | GPL-3.0 | https://github.com/freerouting/freerouting, tag `v2.6.0` | `pcbx/ext/freerouting/freerouting-cli.exe` + `LICENSE` (54.1 MB; no Java needed) |
| `fastroute` | fastroute 0.1.14, Windows x64 | GPL-3.0-or-later | https://github.com/parisxmas/fastroute, tag `v0.1.14` | `pcbx/ext/fastroute/fastroute.exe` + `LICENSE`, `NOTICE` (4.4 MB) |
| `kicadroutingtools` | KiCadRoutingTools 0.24.2 (router `py_router/` + prebuilt core `grid_router.pyd`) | MIT | https://github.com/drandyhaas/KiCadRoutingTools, tag `v0.24.2` | `pcbx/ext/kicadroutingtools/` + `LICENSE` (12.6 MB; the GUI plugin, the placer and every helper that asks an online service are left out) |
| `trouting` | Trouting 0.4.8 (router package + prebuilt core DLL) | MIT | https://github.com/TommyHolt/trouting, tag `v0.4.8` | `pcbx/ext/trouting/` + `LICENSE` (0.3 MB; the GUI plugin and the part that downloads packages are left out) |

What the licences ask of the owner: **GPL-3.0** (Freerouting, fastroute) - using the programs is unrestricted;
whoever passes the binaries on must pass the licence text along (it lies beside each program) and offer the
source (the tags above are the exact sources). pcbx is not a derivative work: it exchanges Specctra DSN / SES
files with a separate process. **MIT** (KiCadRoutingTools, Trouting) - keep the copyright notice and the licence
text with the copies (the `LICENSE` file of each folder). The Python packages these programs import (numpy,
scipy, shapely) are pcbx's own pinned wheels below. Routers that were looked at and are not a backend, with the
reason for each: `pcbx/ext/ROUTER_SURVEY.md`.

## Python packages (offline wheels in `vendor/wheels`, pinned in `requirements.txt`)

| Package | Version | Licence | Used for |
|---|---|---|---|
| numpy | 2.5.5 | BSD-3-Clause | arrays, grids |
| scipy | 1.18.1 | BSD-3-Clause | sparse solvers, image operations on grids |
| shapely (bundles GEOS, LGPL-2.1) | 2.2.0 | BSD-3-Clause | exact geometry |
| PyYAML | 6.0.4 | MIT | knowledge base, part library |
| Pillow | 13.0.0 | MIT-CMU (HPND) | before / after images |
| numba | 0.68.1 | BSD-2-Clause | compiled search loops without a compiler at run time |
| llvmlite (bundles LLVM, Apache-2.0 WITH LLVM-exception) | 0.50.0 | BSD-2-Clause | needed by numba |
| kicad-python (kipy) | 0.9.2 | MIT | KiCad IPC API (plugin) |
| protobuf | 5.29.6 | BSD-3-Clause | needed by kicad-python |
| pynng (bundles nng, MIT) | 0.9.0 | MIT | needed by kicad-python |
| jsonschema, jsonschema-specifications, referencing | 4.26.0, 2025.9.1, 0.37.0 | MIT | needed by kicad-python |
| rpds-py | 2026.9.1 | MIT | needed by referencing |
| attrs | 26.1.0 | MIT | needed by jsonschema |
| typing_extensions | 4.16.0 | PSF-2.0 | needed by kicad-python |
| zstandard | 0.25.0 | BSD-3-Clause | needed by kicad-python |
| cffi, pycparser | 2.1.1, 3.12 | MIT, BSD-3-Clause | needed by pynng |
| sniffio | 1.3.1 | MIT OR Apache-2.0 | needed by pynng |

The licence of each package is the one its project publishes for that version; the wheel files contain the full
texts (`*.dist-info/LICENSE*`).

## Programs called, not shipped

| Program | Licence | Used for |
|---|---|---|
| KiCad 9.0.6 (`kicad-cli`, `pcbnew` Python) | GPL-3.0-or-later | DRC, parity, zone fill, DSN / SES, netlist, plots - called as a separate program |
| Java runtime on the PC | its own | not needed: the Freerouting backend runs the native build; a `freerouting-*.jar` put into `pcbx/ext/freerouting/` would be used only when the `.exe` is missing (Java 25 or later) |

## Code and data of the owner, reused

| What | From | Note |
|---|---|---|
| `pcbx/twin/` (part classification, `models/parts.yaml`) | `Desktop\kicad_plugin\twinlib`, `models` | unchanged copies with a header |
| `tools/progress_dashboard.py`, `tools/progress_update.py`, `run_progress.bat` | `Desktop\kicad_plugin\tools` | adapted |
| notes, CSVs, checkpoints in `sources/`, `boards/` | `Desktop\FC`, `simulation`, `kicad_plugin`, `foc_g431`, `automation`, `pcb workshop` | copies, hashes in `boards/SOURCES.md` |

## Public boards in the benchmark (data only, not part of the tool)

| Board | Source | Licence |
|---|---|---|
| `boards/public_motormonster` | https://github.com/CarVac/MotorMonster @ ff22eadab0ff | CERN-OHL-S-2.0 |
| `boards/public_devobordo` | https://github.com/Travis8795/devobordo @ 5823d7a0d7fc | MIT |
| `boards/public_rp2040_minimal` | https://github.com/tommy-gilligan/RP2040-minimal-design @ 7a3e5234447a | BSD-3-Clause |

The KiCad demo boards among the kicad_plugin test boards (complex_hierarchy, ecc83, multichannel_mixer,
pic_programmer, stickhub, video) come with KiCad (their licence: KiCad's demo files); the other test boards were
collected by the owner's digital-twin work (`sources/kicad_plugin/REPORT.md`).

## Formulas

IPC-2152 curve fit and correction factors: L. Rozenblat, https://www.smps.us/pcb-calculator.html (after J. Olson).
IPC-2141A impedance formulas, IPC-2221B Table 6-1: quoted as formulas and table values with the standard named.
