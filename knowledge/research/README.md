# knowledge/research - how others solve it, and what pcbx v2 borrows (day 0)

The owner's order (2026-12-07, word for word in `swarm/OWNER_ORDERS.md`, no. 4): v1 built its placer and router mostly
from its own ideas; v2 first finds out how others have solved these problems and borrows what fits. Methods are
chosen from what was found, not from intuition alone. The PCB rules - IPC currents, clearances, DFM - stay pcbx's own.

One file per topic, 200 lines at most, in this order:

1. **The problem in pcbx's words** (three lines; which feature and checklist item it serves).
2. **Methods found** - a table: method | where it comes from (chip physical design, FPGA place and route, PCB research,
   an open-source tool, a commercial tool, another field) | what it does in two lines | what it costs (time to build,
   run time) | the source.
3. **The ONE chosen, and why** - against the others, with the numbers that decide (what it guarantees, what it costs
   in the five days). A fallback if it fails.
4. **What does not fit a PCB** - parts of every shape and size, through-hole vias that block every layer, high currents
   and wide tracks, IPC rules, few layers, pads as obstacles - and how the chosen method is bent to it.
5. **Sources** - papers, documentation, repositories (link, and what was read of it).
6. **Licences** - of every piece of code or algorithm borrowed. pcbx is MIT: code under GPL or an unclear licence is
   not copied; its ideas may be used, written anew. Patented methods are named as such.
7. **THE CHOICE, in five lines** - what will be built, on which day, measured by which test. The coordinator approves
   exactly this block (a row in `swarm/DECISIONS.md`).

| Topic file | Builder | Task | Serves |
|---|---|---|---|
| `areas_and_routability.md` | BUILDER-A | A-001 | F1: areas as blocks with boundary pins, the proof of routability, the last open connections |
| `placement_and_adjustment.md` | BUILDER-A | A-002 | F1-2 electrical placement, F5 small moves |
| `power_regions.md` | BUILDER-B | B-001 | F2 |
| `fanout.md` | BUILDER-B | B-002 | F3 |
| `length_tuning.md` | BUILDER-B | B-003 | F4 |
| `parameters_and_interface.md` | BUILDER-C | C-003 | F6 |
| `measures.md` | BUILDER-C (for the CHECKER) | C-004 | the benchmark and the feature tests |

Follow any lead, also into another builder's topic, and send it to the builder it concerns. Time box: day 1 09:00.
