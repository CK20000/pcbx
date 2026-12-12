| Switch | Feature | In this version | Tasks | What it is | An off switch waits for |
|---|---|---|---|---|---|
| `V2-OUTLINE-FP` | FIX | ON | C-001 | Outline reader: footprint drawings on Edge.Cuts count (Board.outline_found, the no-outline stop, the plugin... |  |
| `V2-NO-MEMORY-BOUND` | FIX | ON | B-010 | Router: the memory stop of pcbx/route/run.py and the cell budget of pcbx/route/grid.py out (grid then chose... |  |
| `V2-PLACE-NO-MEMORY-STOP` | FIX | off | A-010 | Placer: the memory stop of pcbx/place/placer.py and candidate caps argued with memory out |  |
| `V2-AREA` | F1 | ON | A-101 | F1-1 the area model and the selection sources (blocks, sheets, picked parts) |  |
| `V2-AREA-PLACE` | F1 | ON | A-102, A-113 | F1-2 electrical placement inside an area |  |
| `V2-AREA-PROVE` | F1 | ON | A-103, A-108, A-114, A-116, A-117 | F1-3 the area proof by routing and KiCad's DRC; not proven = nudge, grow, or the exact report |  |
| `V2-AREA-JOIN` | F1 | ON | A-104, A-106 | F1-4 boundary pins of a proven area and the board-level job between giant ICs |  |
| `V2-AREA-RESERVE` | F1 | off | A-105 | F1-5 reserved channels and via sites through areas |  |
| `V2-POWER-REGIONS` | F2 | ON | B-202 | F2-2 regions shaped from the vias and re-shaped when they move (as on the owner's H743 flight controller) |  |
| `V2-FANOUT-INWARD` | F3 | ON | B-302, B-308 | F3-2 inward fan-out: pin, stub under the body, via |  |
| `V2-FANOUT-FIRST` | F3 | off | B-303 | F3-3 fan-out wired into the area proof and the power regions |  |
| `V2-LENGTH-TUNE` | F4 | ON | B-401, B-402, C-616, B-404, C-617, B-414, B-415, B-416, B-417, B-418, C-742 | F4-1 high-speed groups, their targets by calculation, the project's length rules |  |
| `V2-NUDGE` | F5 | ON | A-501 | F5-1 the nudge: smallest move that opens the path |  |
| `V2-PARAMS` | F6 | ON | C-601 | F6-1 the parameter calculation: one registry, every value with its reason |  |
| `V2-JSON-STDOUT` | F6 | ON | C-604 | F6-4 one JSON document on stdout for every command |  |
| `V2-ROUTE-CONFINED` | F3 | ON | B-304, B-305 | Routing confined to an area for the proof of F1: v1's router with keep-in, closed areas, via sites and exit... |  |
| `V2-GUARD-WIDTH` | F4 | off | B-411 | Fast-net guard as wide as the plane's cut (v1's B-369 / L-765): the own router's guard under a fast track u... |  |
| `V2-NOISE-KEPT-OFF` | F4 | off | B-413 | HR-SI-05 in the router's fields (v1's B-351 / L-750): noisy copper (switch nodes, USB, video) kept 3.0 mm f... |  |
| `V2-WIDTH-PLANES` | F2 | ON | B-211 | A plane of the plan that carries NO ground on the input is no width plane (v1's B-359 / L-731): where rules... |  |
| `V2-PLACE-FIXED-ORDER` | FIX | ON | A-011 | The placement lays its manual spokes in a fixed order, so that a place row that lays two or more spokes rep... |  |
| `V2-L752` | CARRY | ON | C-802 | v1's never-judged candidate L-752 (v1 B-354) laid on v2's files behind V2-L752: a net that lost its copper... |  |
| `V2-TROUTING-WORKERS` | FIX | ON | C-607 | FIX-2, one more memory path: the second router (trouting) gets the workers pcbx asks for - its fit_jobs no... |  |
| `V2-ROUTE-CLOSURE` | F1 | ON | B-307, B-323, B-326 | `pcbx.route.run.lay` under a closure: v1's whole route stage with the proven areas shut and their pins as e... |  |
| `V2-ISLAND-VIA` | F2 | ON | C-609, C-611 | A piece of pour that hangs on ONE pad gets a via of its net onto the same net's pour on the other side befo... |  |
| `V2-BUNDLE-ESCAPE` | F1 | off | A-110, A-112 | Bundle escape: a row of fine-pitch pins leaves as a bundle - straight stubs side by side, turned in order (... |  |
| `V2-STACKUP-SHEETS` | FIX | off | C-613 | The stack-up reader takes EVERY sheet of a dielectric (KiCad 9 writes the bare word `addsublayer`): pcbx/bo... |  |
| `V2-ROUTE-PAIR-LEGS` | F1 | off | B-311 | Confined route: a differential pair finds its way past parts that sit in the pair (ESD diodes between a hub... |  |
| `V2-POUR-PAD-CURRENT` | F1 | off | B-312, C-620 | The pour guard reads the current of the PAD the fill serves, not the net's whole current (`pour_squeezed`:... |  |
| `V2-VIA-GROUPS` | F1 | off | B-313 | Via groups: a connection whose current needs N vias at one place gets them together (the router lays single... |  |
| `V2-CRYSTAL-KEEPOUT` | F5 | ON | A-115 | A crystal's keep-out is a PLACEMENT rule too (D-059, HR-SI-06): a kind `crystal` in pcbx.place.legal - no p... |  |
| `V2-POUR-STITCH` | F2 | ON | B-314 | The board job pays the via debt of its pours (D-064): stitching vias in a pour's own fill until the judge's... |  |
| `V2-HANGING-VIA-ASK` | F2 | ON | C-615 | A hanging pad that can hold no via is passed at once (pcbx/route/power.py): the via field is asked before t... |  |
| `V2-PAIR-CLEARANCE-IN-FORCE` | F6 | ON | C-618 | The rules engine solves a differential pair with the clearance IN FORCE for its two nets, not the profile's... |  |
| `V2-AREA-RIPUP` | F1 | ON | B-318, A-122 | Rip-up inside an area: the confined route takes back copper of its own that boxes a later connection in and... |  |
| `V2-AREA-GUESTS` | F1 | off | A-118 | An exit of a net with a current says its rating (D-076): `amps` = the area's own load on that net, and the... |  |
| `V2-ROUTE-DEADLINE` | FIX | ON | B-321 | The route stage's own DEADLINE: a watch beside `lay` ends the stage at its limit with the board it has and,... |  |
| `V2-L737` | CARRY | off | C-803 | v1's never-judged candidate L-737 (v1 B-328) laid on v2's files behind V2-L737: the settle's all-off round... |  |
| `V2-L728` | CARRY | ON | C-804 | v1's never-judged candidate L-728 (v1 B-326, `via.single`) laid NARROWER than v1 behind V2-L728: the single... |  |
| `V2-ROUTE-SPOKES-AT-CHECKPOINT` | FIX | ON | B-324 | The route stage keeps the time for the spokes of pads the INPUT brought starved: system76_launch.route ends... |  |
| `V2-PLACE-NEVER-NO-BOARD` | FIX | ON | A-121 | A place row never ends with no board (D-065): system76_launch.place places its 361 parts, is refused by its... |  |
| `V2-ROUTE-NO-DANGLING-END` | F1 | off | B-325 | The router lays no LAST piece shorter than half the track's width: KiCad reads such a segment as dangling,... |  |
| `V2-REGION-MARGIN` | F2 | off | B-213 | F2-3: a region's MARGIN as a zone of its own (V2-REGION-MARGIN) - where a neck is narrower than the current... |  |
| `V2-ROUTE-GROUP-RIPUP` | F1 | off | B-329 | The board's retry list takes a blocking net up ONCE for all the connections it boxes in (the group rip-up o... |  |
| `V2-POUR-REJOIN` | F2 | off | B-330 | A pour the run's copper parted is joined again by VIAS, not by a track: the cut-off piece gets its via onto... |  |
| `V2-BUNDLE-NEXT-PLACE` | F1 | off | A-123 | The bundle's fan is asked AGAIN at the anchor's next place (V2-BUNDLE-NEXT-PLACE): today one pin that canno... |  |
| `V2-BUNDLE-PART` | F1 | off | A-124 | A bundle's fan is tried where at most a quarter of its pins are stopped (V2-BUNDLE-PART): those pins fall t... |  |
| `V2-GATE-PLANE-AREA` | FIX | ON | B-333 | The run's own gate and its readings grant the plane-AREA factor its rules sized with (V2-GATE-PLANE-AREA):... |  |
| `V2-NUDGE-FANOUT` | F5 | off | B-501 | F5-2, the router side (1): the inward fan-out asks the nudge - a pin left unserved by a two-pad part in its... |  |
| `V2-AREA-ONE-SIDE` | F1 | off | A-129 | The controller's block: the largest class of A-127's last failing rows gets its mend (the table work\BUILDE... |  |
| `V2-AREA-SIDE-BY-NET` | F1 | ON | A-130 | The controller's block, the next class: after V2-AREA-ONE-SIDE the largest class of failing rows that is le... |  |
