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

## Tools for `REPORT.pdf` (wheels in `vendor/report_pdf/wheels`; reportlab, pypdf and charset-normalizer unpacked in `vendor/report_pdf/site`; NOT part of pcbx and NOT in `.venv`)

Fetched from PyPI on 2026-12-06 for the owner's order of that day ("also produce REPORT.pdf"; D-448). Only
`tools/make_report_pdf.py` uses them, from that folder; pcbx never imports them and `setup_env.bat` does not install
them. The fonts in the PDF are the Bitstream Vera files that reportlab brings (`bitstream-vera-license.txt` beside
them) and the PDF's own Courier. The tool reads the Markdown with a reader of its own (the report is written in
GitHub's dialect of lists). ALSO IN THE FOLDER, NOT USED BY THE PDF: reportlab's wheel lays more fonts into
`vendor/report_pdf/site/reportlab/fonts` - DarkGarden under the GNU GPL v2 or later (`DarkGarden-copying.txt`,
`DarkGarden-copying-gpl.txt`) and Type 1 font files (`.afm` / `.pfb`); Pillow is not unpacked there - the tool
uses the one in `.venv`.

| Package | Version | Licence | Used for | sha256 of the wheel (first 12) |
|---|---|---|---|---|
| reportlab | 5.1.3 | BSD-3-Clause (its `LICENSE`) | sets the pages of the PDF | 1e2f6879aa1c |
| pypdf | 7.3.0 | BSD-3-Clause | reads a PDF back (the tool's own check, the checker's reading) | bbd889459bc1 |
| charset-normalizer | 3.5.3 | MIT | needed by reportlab | 40b2ba91f085 |
| Pillow | 13.0.0 | MIT-CMU (HPND) | the same wheel as in `vendor/wheels`; reportlab reads the pictures with it | ff3fe9eb621f |

The plots in `report_images/` were drawn by the coordinator with matplotlib in its own tool's Python; matplotlib is
not in the project and nothing of it is shipped - the plotted numbers are in `report_images/plot_data.json`.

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

## Designs of other people in the benchmark (data only, not part of the tool)

Every folder `bench/boards/<name>` below holds the design's own licence file(s) and a `SOURCE.json`: the project, its
author, the link at the commit or tag, the licence, and what pcbx changed (a benchmark input has its routing taken
off - the share-alike licences ask that this is said). `boards/<name>` holds the copy as it was read at the source.

| Board | Project | Author | Source | Licence | Licence file(s) |
|---|---|---|---|---|---|
| `aioc` | AIOC - the ham radio 'All-in-one-Cable' | Simon Kueppers (the licence's copyright line; skuep: the repository's owner and the commit's author) | https://github.com/skuep/AIOC @ 159895aac4c4 | MIT | `LICENSE.md` |
| `buspirate5` | Bus Pirate 5 - a universal serial-interface tool (board revision 10A) | Ian Lesnet, Where Labs LLC (the licence's copyright line; the repository: DangerousPrototypes) | https://github.com/DangerousPrototypes/BusPirate5-hardware @ acb9cd667ce6 | MIT | `LICENSE.TXT` |
| `catsniffer` | CatSniffer v3 (the board's title block: Cat-Stick, rev v3.2) | Electronic Cats | https://github.com/ElectronicCats/CatSniffer @ f7af615e3b0c | CERN OHL v1.2 (the hardware) | `LICENSE.md` |
| `complex_hierarchy` | KiCad demo project demos/complex_hierarchy | the KiCad project's demo files (authors as each file's title block and KiCad's AUTHORS.txt name them) | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/complex_hierarchy tag 9.0.6 | CC BY-SA 4.0 | `LICENSE.CC-BY-SA-4.0` |
| `corne_cherry` | Corne keyboard (crkbd) - corne-cherry v4.1, hot-swap board | foostan (the licences' copyright lines; the commit's author: Kosuke Adachi) | https://github.com/foostan/crkbd @ 1747b2623b01 | MIT and CC BY 4.0 (two licence files at the root; the README does not say which holds for the board) | `LICENSE_CC`, `LICENSE_MIT` |
| `cynthion` | Cynthion - a USB test instrument | Great Scott Gadgets (the licence's copyright line; the commit's author: Michael Ossmann) | https://github.com/greatscottgadgets/cynthion-hardware @ babfb2332e1c | CERN-OHL-P v2 | `LICENSE` |
| `ecc83_tube_amp` | KiCad demo project demos/ecc83 | the KiCad project's demo files (authors as each file's title block and KiCad's AUTHORS.txt name them) | https://gitlab.com/kicad/code/kicad/-/tree/8.0.9/demos/ecc83 tag 8.0.9 | CC BY-SA 4.0 | `LICENSE.CC-BY-SA-4.0` |
| `glasgow_revc3` | Glasgow Interface Explorer, revision C3 | Glasgow Interface Explorer contributors (the licence's copyright line) | https://github.com/GlasgowEmbedded/glasgow @ fe84050f284b | 0BSD or Apache-2.0, at the user's choice | `LICENSE-0BSD.txt`, `LICENSE-Apache-2.0.txt`, `license.rst` |
| `hackrf_one` | HackRF One - a wideband software-radio transceiver | Great Scott Gadgets (the licence's copyright line; the source's README: 'principal author: Michael Ossmann') | https://github.com/greatscottgadgets/hackrf @ 6166455ade26 | CERN-OHL-P v2 for the hardware (hardware/hackrf-one/LICENSE) | `LICENSE` |
| `libresolar_bms_c1` | Libre Solar BMS C1 - a battery management system | Libre Solar (the repository's owner; the commit's author: Martin Jäger) | https://github.com/LibreSolar/bms-c1 @ 7c2dcc1c4f26 | CERN-OHL-W v2 for the hardware (the documentation: CC BY-SA 4.0) | `LICENCE` |
| `lumenpnp_mobo` | LumenPnP - the motherboard of Opulo's open-source pick-and-place machine | Opulo (the licence notice: 'LumenPnP is (c) by Opulo'; the commit's author: Stephen Hawes) | https://github.com/opulo-inc/lumenpnp @ 64cf68d5b798 | CERN-OHL-W v2 for the hardware designs; the KiCad libraries under lib/kicad/: CC BY-SA 4.0 | `LICENSE` |
| `moteus_x1` | moteus x1 brushless servo controller | mjbots (the repository's owner; Josh Pieper: the commit's author) | https://github.com/mjbots/moteus @ dfd74db65ce3 | Apache-2.0 | `LICENSE` |
| `multichannel_mixer` | KiCad demo project demos/multichannel | the KiCad project's demo files (authors as each file's title block and KiCad's AUTHORS.txt name them) | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/multichannel tag 9.0.6 | CC BY-SA 4.0 | `LICENSE.CC-BY-SA-4.0` |
| `olimex_esp32_poe` | OLIMEX ESP32-PoE, hardware revision M2 | Olimex Ltd | https://github.com/OLIMEX/ESP32-POE @ deb38a377d50 | Apache-2.0 (the hardware) | `LICENSE` |
| `pic_programmer` | KiCad demo project demos/pic_programmer | the KiCad project's demo files (authors as each file's title block and KiCad's AUTHORS.txt name them) | https://gitlab.com/kicad/code/kicad/-/tree/8.0.9/demos/pic_programmer tag 8.0.9 | CC BY-SA 4.0 | `LICENSE.CC-BY-SA-4.0` |
| `pico_ice` | pico-ice, board revision 3 | tinyVision.ai Inc. (the licence's copyright line) | https://github.com/tinyvision-ai-inc/pico-ice @ 00e13360969d | MIT | `LICENSE` |
| `public_devobordo` | devobordo | as the licence file names | https://github.com/Travis8795/devobordo @ 5823d7a0d7fc | MIT | `LICENSE` |
| `public_motormonster` | motormonster | as the licence file names | https://github.com/CarVac/MotorMonster @ ff22eadab0ff | CERN-OHL-S-2.0 | `LICENSE` |
| `public_rp2040_minimal` | rp2040_minimal | as the licence file names | https://github.com/tommy-gilligan/RP2040-minimal-design @ 7a3e5234447a | BSD-3-Clause | `LICENSE.txt` |
| `royalblue54l_feather` | KiCad demo project demos/royalblue54L_feather | Lord's Boards (https://github.com/LordsBoards); the README's note: 'Modified by KiCad Project Feb 17, 2025 - Removed Manufacturing files - Update README.md' | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/royalblue54L_feather tag 9.0.6 | CERN-OHL-P v2 | `LICENSE` |
| `sparkfun_xrp` | SparkFun XRP Controller | SparkFun Electronics | https://github.com/sparkfun/SparkFun_XRP_Controller @ 86c4cd7fbc40 | CC BY-SA 4.0 (the hardware) | `LICENSE.md` |
| `stickhub` | KiCad demo project demos/stickhub | Stefan Hamminga, https://rbts.co (the demo's README.md) | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/stickhub tag 9.0.6 | CC BY-NC-SA 4.0 with the author's commercial-use exemption, version 1.0.0 | `LICENSE.md` |
| `system76_launch` | System76 Launch - a configurable keyboard with a USB hub | System76 (the repository's owner; the README: registered open source hardware, OSHWA UID US001062) | https://github.com/system76/launch @ 04dc963adad4 | GPL v3 for the PCB (the chassis: CC BY-SA 4.0) | `LICENSE.md` |
| `thunderscope` | ThunderScope, hardware revision 5.3 | EEVengers (the root licence's copyright line; Aleksa Bjelogrlic: the commit's author) | https://github.com/EEVengers/ThunderScope @ df2b845927f9 | CERN-OHL-P v2 (the hardware) | `LICENSE`, `LICENSE_HARDWARE` |
| `tinytapeout_rp2040` | KiCad demo project demos/tiny_tapeout | not named in the demo's own files | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/tiny_tapeout tag 9.0.6 | Apache License 2.0 | `LICENSE.txt` |
| `ulx4m` | ULX4M-LS: ECP5 FPGA module in the Compute Module 4 form | Intergalaktik d.o.o. (the licence's copyright line; Goran Mahovlic) | https://github.com/intergalaktik/ulx4m @ a1ec45ee4988 | CERN-OHL-S v2 or later | `LICENSE.md` |
| `video_4layer` | KiCad demo project demos/video | the KiCad project's demo files (authors as each file's title block and KiCad's AUTHORS.txt name them) | https://gitlab.com/kicad/code/kicad/-/tree/9.0.6/demos/video tag 9.0.6 | CC BY-SA 4.0 | `LICENSE.CC-BY-SA-4.0` |

NOT CLEARED - no licence is stated anywhere in the tree for these (the owner's own designs and the synthetic
fixtures of his earlier project); it is his to give, and until then they cannot travel to another repository:
`automation`, `esc_rev1`, `foc_g431`, `h743_fc`, `pw_foc_drive`, `pw_test1`, `pw_test2`, `sensor_board`, `synth_g4_6layer`, `synth_led_2layer`, `synth_led_6layer`, `synth_unknown_parts`.


KiCad's own demo projects among them (complex_hierarchy, ecc83_tube_amp, multichannel_mixer, pic_programmer,
royalblue54l_feather, stickhub, tinytapeout_rp2040, video_4layer) are byte for byte the files of KiCad's tags 9.0.6 and
8.0.9 (`boards/<name>/SOURCE.json` holds each file's sha256). ONE OF THEM IS NON-COMMERCIAL: StickHub's own `LICENSE.md` is
CC BY-NC-SA 4.0 with its author's commercial-use exemption - stricter than KiCad's general CC BY-SA 4.0 line for its demos.
Every licence was read at its source twice (the coordinator, then the CHECKER on 2026-12-10: 42 licence files, 36 the
source's bytes, 6 the same text but for line ends). `bench/tests/test_board_licences.py` holds the folders to this.

## New sample boards in `boards_new/` (data only; NOT part of the tool and NOT in the benchmark)

Downloaded on 2026-12-06 on the owner's order (task K-520, CHECKER-V; every licence read again at its source by
CHECKER-V2), saved untouched, one folder per board with the source's own licence file beside the KiCad files.
`boards_new/README.md` has the list with what each board is; each folder's `SOURCE.json` has the link, the commit and
the sha256 of every file.

| Board | Source | Author | Licence (of the hardware) |
|---|---|---|---|
| `boards_new/lumenpnp_mobo` | https://github.com/opulo-inc/lumenpnp @ 64cf68d5b798 | Opulo (Stephen Hawes) | CERN-OHL-W v2 (the KiCad libraries in `lib/kicad/`: CC BY-SA 4.0) |
| `boards_new/libresolar_bms_c1` | https://github.com/LibreSolar/bms-c1 @ 7c2dcc1c4f26 | Libre Solar (Martin Jäger) | CERN-OHL-W v2 |
| `boards_new/bitaxe_ultra` | https://github.com/skot/bitaxe @ 942bbd97aab0 | skot | CERN-OHL-S v2 |
| `boards_new/hackrf_one` | https://github.com/greatscottgadgets/hackrf @ 6166455ade26 | Great Scott Gadgets (Michael Ossmann) | CERN-OHL-P v2 |
| `boards_new/cynthion` | https://github.com/greatscottgadgets/cynthion-hardware @ babfb2332e1c | Great Scott Gadgets (Michael Ossmann) | CERN-OHL-P v2 |
| `boards_new/librevna` | https://github.com/jankae/LibreVNA @ e21e2fe218b7 | Jan Käberich | GPL v3 |
| `boards_new/system76_launch` | https://github.com/system76/launch @ 04dc963adad4 | System76 | GPL v3 |
| `boards_new/buspirate5` | https://github.com/DangerousPrototypes/BusPirate5-hardware @ acb9cd667ce6 | Ian Lesnet, Where Labs LLC | MIT |
| `boards_new/aioc` | https://github.com/skuep/AIOC @ 159895aac4c4 | Simon Kueppers | MIT |
| `boards_new/corne_cherry` | https://github.com/foostan/crkbd @ 1747b2623b01 | foostan (Kosuke Adachi) | MIT and CC BY 4.0 (two licence files at the source; it does not say which holds for the board) |

Four things a reader should know, as `boards_new/README.md` says them in full: the licence notice of `lumenpnp_mobo`
names the hardware by two folders (`./pnp/cad`, `./pnp/pcb`) that the boards no longer stand in at that commit
(`./src/PCB`) - the notice was not moved with them, and Opulo's logo and names are kept out of the licence;
`corne_cherry` carries two licence files; `librevna` has one GPL v3 file for software and hardware alike; for
`hackrf_one`, `system76_launch` and `libresolar_bms_c1` the hardware is licensed apart from the software - the table
names the hardware's licence.

## Formulas

IPC-2152 curve fit and correction factors: L. Rozenblat, https://www.smps.us/pcb-calculator.html (after J. Olson).
IPC-2141A impedance formulas, IPC-2221B Table 6-1: quoted as formulas and table values with the standard named.
