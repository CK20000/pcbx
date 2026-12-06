# pcbx/ext - external programs and their licences

Written by BUILDER-B (task B-302), 2026-12-01. The coordinator compiles the root `LICENSES.md` from this file.

Everything in this folder was written by somebody else and is used unchanged: pcbx starts these programs as
separate processes on a copy of the board (`pcbx/route/backends/<name>.py`) and never links their code into its
own. Each folder holds the licence text that came with the program. Nothing here needs a compiler, an installer,
Java or the internet to run; nothing was installed outside ES. The downloads were made once, on 2026-12-01, from
the release pages named below; the SHA-256 of each download was computed on this PC, and where the publisher
gives a checksum file it was compared.

`MANIFEST.json` pins the size and SHA-256 of every file of the four programs
(`.venv\Scripts\python.exe pcbx\ext\make_manifest.py --check`).

## Programs pcbx runs

| Backend | Program and version | Licence | Source | What was downloaded | SHA-256 of the download |
|---|---|---|---|---|---|
| `freerouting` | Freerouting 2.6.0, native command-line build for Windows x64 | GPL-3.0 | https://github.com/freerouting/freerouting, tag `v2.6.0` (commit `aa7d6c0a0dc8b2e861fe20a501839ac5a6a79519`) | `freerouting-cli-2.6.0-windows-x64.zip`, 22 346 948 bytes, https://github.com/freerouting/freerouting/releases/download/v2.6.0/freerouting-cli-2.6.0-windows-x64.zip | `2a93b1521468a2c8f27dadd2ac891b831448968e1ab8d5d3cf390d73b7fec263` (equal to the publisher's `freerouting-cli-2.6.0-checksums.txt`) |
| `fastroute` | fastroute 0.1.14, Windows x64 | GPL-3.0-or-later | https://github.com/parisxmas/fastroute, tag `v0.1.14` (commit `19c3b75322da6a0dc2f87a616fc0afe34a98f07e`) | `fastroute-0.1.14-windows-x64.zip`, 2 064 887 bytes, https://github.com/parisxmas/fastroute/releases/download/v0.1.14/fastroute-0.1.14-windows-x64.zip | `a017ebc38b5c8e6cae2b0d8688aff98d65b3bc1c1c98f14c3c51e2eb56109913` (equal to the publisher's `SHA256SUMS.txt`) |
| `kicadroutingtools` | KiCadRoutingTools 0.24.2 (the KiCad add-on package; its Rust core `grid_router` reports 0.24.1) | MIT | https://github.com/drandyhaas/KiCadRoutingTools, tag `v0.24.2` (tag object `b0656b1307e2f6ba9c22a944949c4137a8df8e95`) | `KiCadRoutingTools-0.24.2.zip`, 16 732 710 bytes, https://github.com/drandyhaas/KiCadRoutingTools/releases/download/v0.24.2/KiCadRoutingTools-0.24.2.zip | `24f7a0fc766e2b45f57e6172e9a9c6c620e6bb2d471ffeb7cc3c6e51b237da85` |
| `trouting` | Trouting 0.4.8 (the KiCad add-on package) | MIT | https://github.com/TommyHolt/trouting, tag `v0.4.8` (commit `ec777e1b5aa919bcfc6aca844664713b5a397f7e`) | `trouting-0.4.8-pcm.zip`, 133 416 bytes, https://github.com/TommyHolt/trouting/releases/download/v0.4.8/trouting-0.4.8-pcm.zip; its `LICENSE` from the repository at the tag (the package has none) | `b4aa80fa0c9edec54564abbbe332cf08c4a66d558aec2afa059ca8df1f6b1592` |

## What of each download is kept

| Folder | Kept | Left out |
|---|---|---|
| `freerouting/` (54.1 MB) | `freerouting-cli.exe` (54 042 624 bytes, SHA-256 `a5ab740d1bde66baf66221ca3ad2e4bcf816c57b9e0f1f7688eef22528ee2d5f`: the only file of the archive); `LICENSE` (GNU GPL version 3, from the repository at the tag) | the Java archive `freerouting-2.6.0.jar` (66 225 929 bytes, SHA-256 `a2929fe37767a71d119f52ac99a1615a9aa2b0538742fa514ddafd72a7785729`) was downloaded, measured and deleted: the same passes at the same speed, and it needs Java 25 or later. The backend uses a `freerouting-*.jar` in this folder only when the `.exe` is missing. |
| `fastroute/` (4.4 MB) | `fastroute.exe` (SHA-256 `764d6289173d5a3c66d34bc1c1d8e3e1ceea6121a78c51c7738714ddae23f1e5`), `LICENSE` (GNU GPL version 3), `NOTICE` (derivative of Freerouting; Rust crates under MIT / Apache-2.0) | nothing |
| `kicadroutingtools/` (12.6 MB) | `py_router/` (the router: 178 files), `rust_router/grid_router.pyd` (the prebuilt core `grid_router-windows-x86_64.pyd` under the name the router imports; SHA-256 `0a0a4230ee14b8612e562270b6b6025aaf6b7ba4eca0d04052e437216b1ee7f1`, equal to the separate release asset), `rust_router/Cargo.toml` (the router reads the core's version from it), `krt_capabilities.py`, `krt_registry.py`, `requirements.txt`, `VERSION`, `LICENSE` | the KiCad GUI plugin (`kicad_routing_plugin/`), the placer (`py_placer/`), the bus experiments (`awx/`), the movie tool, the Rust sources and the Linux / macOS cores, the `.claude/` folder and every helper that asks an "AI" service: pcbx calls `py_router/route.py` only |
| `trouting/` (0.3 MB) | the package `trouting/` (router, command line, `core.c` - the loader names the prebuilt core after the hash of this file), `trouting/prebuilt/core-3df2e30277c6-win32-amd64.dll` (SHA-256 `efe4ee6511805436047bbba9118c0a309e4feaa58febabc0f64b2d7eee5e5613`), `trouting_kicad.py` (the part that runs in KiCad's Python), `LICENSE`, `VERSION` | the KiCad GUI plugin (`trouting_plugin.py`), `trouting_wheels.py` (it downloads Python packages from PyPI - pcbx's environment already has numpy, scipy and shapely), the Linux / macOS cores, the icons |

## What the licences ask of the owner

- **GPL-3.0 (Freerouting, fastroute).** Using the programs is unrestricted. Whoever passes the binaries on to
  somebody else must pass the licence text along (it lies beside each program) and offer the source: the tags
  named above are the exact sources. pcbx itself is not a derivative work: it exchanges Specctra DSN / SES files
  with a separate process.
- **MIT (KiCadRoutingTools, Trouting).** Keep the copyright notice and the licence text with the copies: they are
  in the `LICENSE` file of each folder.
- Python packages these programs import (numpy, scipy, shapely) are pcbx's own pinned wheels in `vendor/wheels`;
  their licences are in the root `LICENSES.md`.

## Looked at and not kept

`pcbx/ext/ROUTER_SURVEY.md` lists every router that was looked at, with its licence and the reason it is or is
not a backend. Two more downloads were inspected in the scratch folder and not copied here:
`visible-autorouter-0.3.0.zip` (MIT, 210 996 bytes, SHA-256
`15a9a44bfc8d8628b806d65b25905fd753c4b982471d489b0d3abcd71cdaaace`) and `OrthoRoute-1.0.0-KiCad-PCM.zip` (MIT,
461 182 bytes, SHA-256 `0f6a5943bda8c5327b09a05c8c2a879ead26a20099319405bee268083a85cee5`).
