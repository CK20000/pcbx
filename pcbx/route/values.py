"""
pcbx.route.values - the numbers of pcbx.route that are v2's, declared in the parameter registry (pcbx.params, F6-1;
swarm/INTERFACES.md C.3: a key is declared in the values module of its package, `pcbx params` lists it from there).

    params.resolve("confined.edge_cells", context).value

Today: the six numbers of routing inside an area (pcbx.route.confined, task B-304) and the three numbers the cell of
the fields is chosen by under a time limit (pcbx.route.grid.grid_step, task B-010). v1's own numbers of the router
(widths, clearances, vias) are C-601's (`route.*`, from rules.json and knowledge/preferences.yaml).
"""
from __future__ import annotations

from .. import params

GROUP = "Routing in an area"

params.declare("confined.edge_cells", unit="count", group=GROUP,
               what="cells the search keeps a centre line off the area's edge and off a closed polygon, on top of half the "
                    "track's width",
               value=1, origin="assumed",
               reason="the pieces that are written differ from the cells of the search by less than a cell: a push by the "
                      "missing distance, the first run through a pad's own centre",
               source="pcbx/route/core.py Router._push, _through")
params.declare("confined.end_cells", unit="count", group=GROUP,
               what="cells round an exit of a net that stay open in the band along the area's edge",
               value=3, origin="assumed",
               reason="an exit lies ON the edge, nearer to it than half a track: three cells let the run to it come in from the "
                      "area and end on the point",
               source="pcbx/route/confined.py _Area.track_open (the band is half a width and confined.edge_cells wide)")
params.declare("confined.via_cost", unit="", group=GROUP,
               what="what a layer change costs the search on the way to an exit, in cells",
               value=24.0, origin="assumed", reason="v1's own cost of a via: an exit is laid like any connection",
               source="pcbx/route/core.py Router.route_net (via_cost)")
params.declare("confined.hemmed_max", unit="count", group=GROUP,
               what="how many blockers an open connection names at most (the nearest to its own end first)",
               value=8, origin="assumed", reason="a row of the result stays readable; the first one is where room is missing",
               source="pcbx/route/ripup.py blockers (limit 6 for a rip-up)")
params.declare("confined.tie_step_cells", unit="count", group=GROUP,
               what="cells between two places on a net's tracks where the via that ties a pour a second time is tried",
               value=4, origin="assumed",
               reason="0.2 mm on the usual grid: finer than a via is wide, so a place that fits between two obstacles is met",
               source="pcbx/route/confined.py _tie_pours")
params.declare("confined.tie_tries", unit="count", group=GROUP,
               what="how many places are tried at most for the via that ties one pour a second time (nearest to the pad first)",
               value=240, origin="assumed",
               reason="48 mm of track at 0.2 mm: beyond that the via would no longer stand near the pad whose spokes it saves",
               source="pcbx/route/confined.py _tie_pours")

# ---------------------------------------------------------------- the cell of the fields, by time alone (B-010)
GRID = "Search grid"

params.declare("grid.search_s", unit="s", group=GRID,
               what="seconds the search takes per connection on fields of one million cell-layers (one plain pass, the router "
                    "alone)",
               value=0.107, origin="assumed",
               reason="measured on the owner's PC on 2026-12-07: eight runs of the router alone on four boards at 0.05 and "
                      "0.1 mm, 1.1 M to 53.4 M cell-layers - the least-squares line; each run within a factor of 2.2 of it",
               source="pcbx/route/grid.py SEARCH_S (work/BUILDER-B/scratch/b010_fit)")
params.declare("grid.search_exponent", unit="", group=GRID,
               what="how the seconds per connection grow with the cell-layers of the fields (their power)",
               value=0.67, origin="assumed",
               reason="the same eight measurements: half the cell is four times the cells and 1.4 to 3.8 times the searching",
               source="pcbx/route/grid.py SEARCH_EXPONENT")
params.declare("grid.passes", unit="", group=GRID,
               what="plain passes of the search over the board's connections that the run's time limit has to hold before a "
                    "board above the proven size gets the 0.05 mm cell (how many times the seconds of one pass: it need not "
                    "be a whole number)",
               value=6.0, origin="assumed",
               reason="video_4layer.route in the floor: its copper took 5.9 plain passes at 0.1 mm and the limit ended it; "
                      "the fine cell must not be taken where even that is not there",
               source="pcbx/route/grid.py PASSES (results/runs/floor_a/video_4layer.route/out/run.json: times)")
