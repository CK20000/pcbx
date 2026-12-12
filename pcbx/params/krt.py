"""
pcbx.params.krt - what stands in pcbx for each option of KiCadRoutingTools' dialog (task C-602, F6-2).

The owner knows KiCadRoutingTools' plugin: a dialog of tabs with about a hundred fields to fill in. pcbx fills its
values in itself and says why (pcbx.params). This table answers, option by option, "where is that field in pcbx?":

    table(context=None) -> [{"tab", "option", "flag", "default", "kind", "counterpart": [...], "says"}]

    tab, option   as KiCadRoutingTools names them (its README "Plugin Tabs" and docs/configuration.md, differential-
                  pairs.md, route-plane.md, power-nets.md, read 2026-12-07). The GUI is no part of pcbx's vendored
                  copy (pcbx/ext/kicadroutingtools holds the routers); every `flag` here is one of the vendored
                  version's own (its `--capabilities` list), and `default` is read from ITS routing_defaults.py:
                  {"name", "value"} - or {"value": text} where the tool computes it or has none
    kind          "value"    pcbx has the value: `counterpart` names its keys in the registry
                  "command"  the option chooses WHAT is worked on (nets, layers ...): an option of pcbx's command line
                  "none"     pcbx has no such value - `says` gives the reason
                  "later"    it belongs to a feature of pcbx v2 whose values are not declared in this build yet
                             (no row is one since the packages of F2 to F4 are in the tree: the table names their
                             keys as THEY declare them, and pcbx/tests/test_params_krt.py fails on a key that is none)
    counterpart   [{"key", "declared", "scope": [...], and for a value that holds for every board: "value", "unit",
                  "origin", "reason"}] - a key with a scope (net, layer) has one value per net: `pcbx params` lists them
    says          one or two sentences: how pcbx gets the value, or why it has none

The table is data: `pcbx params <project> --krt` prints it in the document (`result.krt`), the plugin shows it.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from . import Context, ParamError, declared, resolve
from .constants import scan

DEFAULTS_FILE = Path(__file__).resolve().parents[1] / "ext" / "kicadroutingtools" / "py_router" / "routing_defaults.py"
TABS = ("Route", "Advanced", "Differential", "Fanout", "Planes", "Auto", "About")
LATER = ("area.", "nudge.", "place.", "precheck.", "via.", "stub.", "zone.", "region.", "tune.", "fanout.", "confined.")
ANY_NET = "one value per net (and layer): the values list shows each with its reason"

# tab, option, flag(s), the name of its default in the tool's routing_defaults.py (or its default as a text), pcbx's keys,
# what pcbx says. A row without keys is "none" - or "command" where its text begins with "pcbx route" / "pcbx ".
OPTIONS = (
    ("Route", "Track width", "--track-width", "TRACK_WIDTH", ("route.track_width",),
     "pcbx calculates the width of every net on every layer: the largest of the project's own rule, the manufacturing "
     "minimum and IPC-2152 for the current the net carries. Edit it per net; never below its floor."),
    ("Route", "Clearance", "--clearance", "CLEARANCE", ("route.clearance",),
     "Per net: the project's own rule, the manufacturing minimum, and IPC-2221B for the net's voltage where "
     "one is known."),
    ("Route", "Via size", "--via-size", "VIA_SIZE", ("route.via_diameter",),
     "Per net: the project's via where it asks for more than the minimum; never less than the drill and two "
     "annular rings."),
    ("Route", "Via drill", "--via-drill", "VIA_DRILL", ("route.via_drill", "route.via_count"),
     "Per net, with the number of vias a layer change needs for the net's current (IPC-2152 on the barrel) - a value "
     "KiCadRoutingTools does not have."),
    ("Route", "Grid step", "--grid-step", "GRID_STEP",
     ("code.route.grid.grid_step_mm", "pref.routing.grid_mm.coarse", "pref.routing.grid_mm.fine"),
     "pcbx's own router works on the 0.05 mm raster of the owner's notes (0.025 mm for short gaps). It is the "
     "engine's, not a field: a coarser raster loses lanes between fine-pitch pads."),
    ("Route", "Via cost", "--via-cost", "VIA_COST", ("pref.routing.cost_per_net.via", "route.via_budget"),
     "pcbx prices a via in the owner's route cost and gives every net class a budget of through vias (none on "
     "a crystal or a switch node)."),
    ("Route", "Max iterations", "--max-iterations", "MAX_ITERATIONS",
     ("code.route.core.max_nodes", "code.route.core.node_budget"),
     "pcbx bounds one search by the cells it may open, and a run by its time limit (`--time-limit`)."),
    ("Route", "Heuristic weight", "--heuristic-weight", "HEURISTIC_WEIGHT", (),
     "pcbx's router has no weight that trades a worse path for speed. When KiCadRoutingTools runs as one of pcbx's "
     "backends it keeps its own default."),
    ("Route", "Max rip-up", "--max-ripup", "MAX_RIPUP",
     ("recovery.limits.rip_up_depth_max", "recovery.limits.rip_ups_per_net_max"),
     "How many nets may be ripped for one open connection, and how often one net - from the owner's adopted "
     "run."),
    ("Route", "Layers", "--layers", "all copper layers", ("route.layers",),
     "pcbx plans the role of every copper layer first (planes, supply regions, signal); a net may use the "
     "layers its class is allowed on. The owner's word: `layer_plan:` of the user file."),
    ("Route", "Layer costs", "--layer-costs", "1.0 for every layer",
     ("code.route.core.layer_cost.signal", "code.route.core.layer_cost.mixed", "code.route.core.layer_cost.power_regions",
      "code.route.core.layer_cost.gnd_plane"),
     "By the role of the layer in the plan: a signal layer is cheap, a pour side dearer, a plane dearest."),
    ("Route", "Nets (selection, filter)", "--nets", "all nets", (),
     "pcbx route <project> --nets NAME,NAME - which nets are worked on is an option of the command, not a value."),
    ("Route", "Component", "--component", "none", (),
     "pcbx area place / prove - pcbx v2 works on the parts of an area the owner drew, with their nets (F1)."),
    ("Route", "Power nets", "--power-nets", "none", ("rules.current",),
     "pcbx finds the supply nets itself (pcbx.classify) and estimates what each carries; the owner's word is "
     "the current (`currents:` of the user file), not a list of names."),
    ("Route", "Power net widths", "--power-nets-widths", "none", ("route.track_width", "rules.temperature_rise"),
     "Not typed in: the width follows from the net's current by IPC-2152 at the temperature rise of the run."),
    ("Route", "Impedance", "--impedance", "IMPEDANCE_DEFAULT",
     ("route.pair_width", "route.pair_gap", "route.pair_impedance", "pref.impedance.targets_ohm.single_ended",
      "pref.impedance.tolerance"),
     "pcbx solves width and gap of every differential pair from the board's stack-up (IPC-2141A) for the "
     "target of its kind. For a single line it holds the target but derives no width from it yet."),
    ("Route", "Add teardrops", "--add-teardrops", "off",
     ("hard.hr_mfg_04.best_length_ratio", "hard.hr_mfg_04.max_length_mm", "hard.hr_mfg_04.best_width_ratio",
      "hard.hr_mfg_04.max_width_mm"),
     "pcbx adds teardrops on signal nets with the owner's four numbers (hard rule HR-MFG-04); not on supplies, "
     "ground and switch nodes."),
    ("Route", "Fab tier", "--fab-tier", "auto", ("fab.track", "fab.clearance", "fab.via_diameter", "fab.via_drill"),
     "pcbx designs to ONE manufacturing profile (JLCPCB's, as the owner uses it) - `--profile`, or `manufacturing:` of "
     "the user file for one board."),
    ("Route", "Escalation", "--escalation", "fab", (),
     "pcbx never retries with smaller vias or clearances than the profile (HR-MFG-01): what cannot be closed "
     "stays open and is reported with its blocker and two fixes."),
    ("Route", "Hole-to-hole clearance", "--hole-to-hole-clearance", "HOLE_TO_HOLE_CLEARANCE", ("fab.hole_to_hole",),
     "The manufacturing profile's minimum between two drilled holes (the owner's word: `manufacturing:` of the "
     "user file)."),
    ("Route", "Board edge clearance", "--board-edge-clearance", "BOARD_EDGE_CLEARANCE", ("fab.copper_to_edge",),
     "The profile's minimum; the project's own edge rule where it asks for more."),
    ("Route", "Same-net pad clearance", "--same-net-pad-clearance", "SAME_NET_PAD_CLEARANCE",
     ("fab.via_in_pad", "hard.hr_mfg_03.via_in_pad_allowed"),
     "A via stands in a pad only where the profile orders filled vias (HR-MFG-03)."),
    ("Route", "Swappable nets", "--swappable-nets", "none", (),
     "pcbx never changes a netlist: a pin swap is the schematic's."),
    ("Route", "Keep-out", "--keepout", "off", (),
     "pcbx obeys the rule areas and keep-outs KiCad itself knows (they are in the board); it reads no extra "
     "user layer."),
    ("Route", "Mask keep-outs", "--mask-keepouts", "MASK_KEEPOUTS", (),
     "No such value: pcbx is judged by KiCad's DRC, which has no rule for copper under mask artwork."),
    ("Route", "Bus routing", "--bus", "off", (),
     "pcbx names the buses itself (pcbx.classify, the patterns of the knowledge base) and reserves a corridor "
     "for each; there is nothing to switch on."),
    ("Route", "Smoothing", "--no-smoothing", "on",
     ("pref.routing.cost_per_net.bend", "pref.routing.cost_per_net.off_angle_mm"),
     "pcbx's own tracks run on 45 degree directions and are pulled tight; bends and off-angle pieces cost in "
     "the route cost."),
    ("Advanced", "Probe iterations", "--max-probe-iterations", "MAX_PROBE_ITERATIONS", (),
     "A knob of that tool's two-phase search; pcbx's search has one phase."),
    ("Advanced", "Turn cost", "--turn-cost", "TURN_COST",
     ("pref.routing.cost_per_net.bend", "pref.routing.cost_per_net.acute"),
     "The owner's route cost prices a bend and forbids an acute one."),
    ("Advanced", "Direction preference cost", "--direction-preference-cost", "DIRECTION_PREFERENCE_COST", (),
     "pcbx has no preferred direction per layer as a number: two signal layers without a plane between them "
     "are checked for parallel runs instead (HR-SI-03)."),
    ("Advanced", "Proximity heuristic factor", "--proximity-heuristic-factor", "PROXIMITY_HEURISTIC_FACTOR", (),
     "A knob of that tool's search (how strongly its estimate is pulled towards crowded places); pcbx's search "
     "has no such term."),
    ("Advanced", "BGA proximity radius", "--bga-proximity-radius", "BGA_PROXIMITY_RADIUS", (),
     "pcbx keeps the pin field of an IC free by planning its escape first (via sites, then lanes), not by a "
     "cost round it."),
    ("Advanced", "BGA proximity cost", "--bga-proximity-cost", "BGA_PROXIMITY_COST", (),
     "pcbx puts no cost round a BGA: the pin field of an IC is kept free by planning its escape first (via "
     "sites, then lanes)."),
    ("Advanced", "Stub proximity radius", "--stub-proximity-radius", "STUB_PROXIMITY_RADIUS", (),
     "A knob of that tool's search: pcbx reserves the way out of every pad before it routes."),
    ("Advanced", "Stub proximity cost", "--stub-proximity-cost", "STUB_PROXIMITY_COST", (),
     "pcbx puts no cost round a stub: the way out of every pad is reserved before anything is routed."),
    ("Advanced", "Via proximity cost", "--via-proximity-cost", "VIA_PROXIMITY_COST", (),
     "A knob of that tool's search; pcbx plans its via sites before it routes and prices a via in the owner's "
     "route cost instead."),
    ("Advanced", "Track proximity distance", "--track-proximity-distance", "TRACK_PROXIMITY_DISTANCE",
     ("hard.hr_si_03.max_parallel_mm", "pref.spacing.sensitive_net_spacing_widths"),
     "pcbx limits what matters electrically: the parallel run of two signals on neighbouring layers, and three "
     "track widths round a sensitive net."),
    ("Advanced", "Track proximity cost", "--track-proximity-cost", "TRACK_PROXIMITY_COST",
     ("pref.routing.cost_per_net.coupling_mm",),
     "The owner's route cost prices a parallel run on the adjacent signal layer per mm."),
    ("Advanced", "Vertical attraction radius", "--vertical-attraction-radius", "VERTICAL_ATTRACTION_RADIUS", (),
     "A knob of that tool's search (it pulls a track towards the copper of its own net on the next layer); "
     "pcbx's search has no such term."),
    ("Advanced", "Vertical attraction cost", "--vertical-attraction-cost", "VERTICAL_ATTRACTION_COST", (),
     "The price that goes with the vertical attraction radius: a term of that tool's search pcbx does not "
     "have."),
    ("Advanced", "Ripped route avoidance radius", "--ripped-route-avoidance-radius", "RIPPED_ROUTE_AVOIDANCE_RADIUS", (),
     "pcbx's rip-up is negotiated: what was ripped is laid again in another order, bounded by the recovery limits."),
    ("Advanced", "Ripped route avoidance cost", "--ripped-route-avoidance-cost", "RIPPED_ROUTE_AVOIDANCE_COST", (),
     "pcbx puts no cost on where a ripped net lay: its rip-up is negotiated and bounded by the recovery "
     "limits."),
    ("Advanced", "Crossing penalty", "--crossing-penalty", "CROSSING_PENALTY", (),
     "pcbx checks the pin order of a fan-out at both ends before any search instead of pricing crossings."),
    ("Advanced", "Ordering strategy", "--ordering", "mps", (),
     "The order is the method's and not a choice: via sites, critical nets (crystals, pairs, clocks, Kelvin), power as "
     "planned pours, then the general signals with negotiated rip-up."),
    ("Advanced", "Routing direction", "--direction", "auto", (),
     "A knob of that tool's search (from which end a connection is started); in pcbx the order of the ends is "
     "the search's own, not a setting."),
    ("Advanced", "Routing clearance margin", "--routing-clearance-margin", "ROUTING_CLEARANCE_MARGIN",
     ("code.route.grid.tol",),
     "pcbx lays copper at the clearance itself and checks every piece exactly before it is written."),
    ("Advanced", "Add debug lines", "--debug-lines", "off", (),
     "pcbx writes what it did to log.txt and report.md of the run folder."),
    ("Advanced", "Verbose", "--verbose", "off", (),
     "pcbx always writes its full log to log.txt of the run folder; there is nothing to switch on."),
    ("Differential", "Width", "--track-width", "DIFF_PAIR_WIDTH", ("route.pair_width",),
     "Solved from the stack-up for the pair's target impedance; the project's own pair geometry is kept where "
     "it has one."),
    ("Differential", "Gap", "--diff-pair-gap", "DIFF_PAIR_GAP",
     ("route.pair_gap", "code.rules.impedance.pair_gap_to_height"),
     "Solved with the width; where nothing else decides, the gap starts at 0.8 of the height over the plane "
     "(the owner's USB pair)."),
    ("Differential", "Min turning radius", "--min-turning-radius", "DIFF_PAIR_MIN_TURNING_RADIUS",
     ("tune.chamfer_widths", "tune.pair_bump_widths"),
     "pcbx lays tracks in 45 degree directions and has no radius to choose: a corner of a tuning bump is cut by one "
     "track width, and every straight piece of a pair's serpentine is at least three track widths long (F4)."),
    ("Differential", "Max setback angle", "--max-setback-angle", "DIFF_PAIR_MAX_SETBACK_ANGLE", (),
     "A knob of that tool's pair router: pcbx leaves a pair's pads on the 45 degree directions of every track."),
    ("Differential", "Max turn angle", "--max-turn-angle", "DIFF_PAIR_MAX_TURN_ANGLE", (),
     "A knob of that tool's pair router; pcbx lays a pair on the 45 degree directions of every track, so no "
     "turn angle is asked for."),
    ("Differential", "Centerline setback", "--diff-pair-centerline-setback", "DIFF_PAIR_CENTERLINE_SETBACK", (),
     "A knob of that tool's pair router (where the pair's centre line starts in front of its pads); pcbx "
     "leaves a pair's pads on the 45 degree directions of every track."),
    ("Differential", "Chamfer extra multiplier", "--diff-chamfer-extra", "DIFF_PAIR_CHAMFER_EXTRA", ("tune.chamfer_widths",),
     "How many track widths a corner of a meander's bump is cut by: a value of pcbx's length tuning (F4)."),
    ("Differential", "Fix polarity", "--polarity-swap-nets", "none", (),
     "pcbx never changes a netlist: P and N stay what the schematic says."),
    ("Differential", "Add GND vias", "--no-gnd-vias", "on",
     ("pref.routing.stitch_via_radius_mm", "pref.routing.cost_per_net.stitch_sensitive"),
     "A layer change of a fast net wants a ground via within the owner's radius; a missing one costs in the "
     "route cost."),
    ("Differential", "Intra-pair matching", "--diff-pair-intra-match", "off",
     ("tune.skew_share", "tune.pair_bump_widths", "tune.pair_bump_gaps", "pref.routing.usb.full_speed.skew_max_mm",
      "pref.routing.usb.high_speed.skew_max_mm"),
     "The skew inside a pair is taken out by low bumps on its shorter line - each three track widths long, the gap "
     "there under twice the pair's gap - to the limit of the pair's kind (F4)."),
    ("Differential", "Length match group", "--length-match-group", "none", (),
     "pcbx tune groups <project> - pcbx finds the groups that must match itself (pairs, buses with a clock); "
     "the owner may name more."),
    ("Differential", "Length match tolerance", "--length-match-tolerance", "LENGTH_MATCH_TOLERANCE",
     ("tune.skew_share", "tune.delay"),
     "Calculated per group from its signal - the interface's own timing budget, or a share of its rise time or bit "
     "time - and turned into millimetres by the delay of the board's own stack-up: not one tolerance for all (F4)."),
    ("Differential", "Meander amplitude", "--meander-amplitude", "MEANDER_AMPLITUDE",
     ("tune.amplitude_max", "tune.amplitude_step", "tune.amplitude_min"),
     "Per layer the largest amplitude of a bump; where that does not fit the amplitude steps down, never below the "
     "smallest one worth laying (F4)."),
    ("Differential", "Meander spacing", "--meander-spacing", "MEANDER_SPACING", ("tune.leg_gap",),
     "The gap between the two legs of a bump, centre line to centre line - per layer, track width and pair (F4)."),
    ("Differential", "Time matching", "--time-matching", "TIME_MATCHING", ("tune.delay",),
     "pcbx tunes by delay where the layers differ: the delay per mm of each layer comes from the stack-up (F4)."),
    ("Differential", "Time match tolerance", "--time-match-tolerance", "TIME_MATCH_TOLERANCE", ("tune.skew_share",),
     "As the length match tolerance: a timing budget per group - the interface's own figure, or a share of its rise "
     "time or bit time - in pcbx's length tuning (F4)."),
    ("Fanout", "Exit margin", "--exit-margin", "BGA_EXIT_MARGIN", ("fanout.rungs", "code.escape.lane_reach_mm"),
     "pcbx's fan-out goes inward where a package has room under its body - a pin is offered via sites on its own "
     "axis (F3) - and its escape counts a lane as free when it leaves the ring of parts round its IC: no margin to "
     "choose."),
    ("Fanout", "Differential pairs", "--diff-pairs", "none", (), "pcbx names the pairs itself (pcbx.classify)."),
    ("Fanout", "Escape direction", "--primary-escape", "horizontal", (),
     "pcbx's fan-out goes INWARD to the planes first and only then outward (F3): the direction follows from where the "
     "pin's net is going, it is not chosen."),
    ("Fanout", "Force escape direction", "--force-escape-direction", "off", (),
     "Not a choice in pcbx: the fan-out goes inward to the planes first and only then outward (F3), by where "
     "the pin's net is going."),
    ("Fanout", "Rebalance escape directions", "--rebalance-escape", "off", (),
     "Not needed in pcbx: the direction of every pin follows from where its net is going (F3), so nothing is "
     "left to rebalance by hand."),
    ("Fanout", "Escape method", "--escape-method", "auto", (),
     "Not a choice in pcbx: the fan-out plans via sites first and then lanes, inward to the planes before "
     "outward (F3)."),
    ("Fanout", "Skip pads with existing fanout", "--check-for-previous", "off", (),
     "pcbx never lays copper twice: copper that is on the board is kept and counted as it is."),
    ("Fanout", "No inner pads on top layer", "--no-inner-top-layer", "off", (), "A knob of that tool's BGA escape."),
    ("Fanout", "Extension (QFN/QFP)", "--extension", "QFN_EXTENSION",
     ("route.neck_length", "code.route.power.neck_search_mm"),
     "A pad narrower than its track is left by a neck of the pad's width, at most 2 mm long."),
    ("Fanout", "Escape layer", "--layer", "the pad's layer", ("route.layers",), "By the layer plan, as for every net."),
    ("Fanout", "Width", "--width", "QFN_TRACK_WIDTH", ("route.stub_width", "route.neck_width"),
     "The least width a stub to one pad may have follows from what that pad can carry."),
    ("Fanout", "Clearance", "--clearance", "QFN_CLEARANCE", ("route.clearance", "fanout.clearance"),
     "The clearance of the pin's net, the same value the router and the rules file use for that net "
     "everywhere; `fanout.clearance` only answers for a part none of whose nets the rules know (F3)."),
    ("Fanout", "Via size", "--via-size", "BGA_VIA_SIZE", ("route.via_diameter", "fanout.via_diameter"),
     "The via of the pin's net, the same value the router uses for that net everywhere on the board; "
     "`fanout.via_diameter` only answers for a part none of whose nets the rules know (F3)."),
    ("Fanout", "Via drill", "--via-drill", "BGA_VIA_DRILL", ("route.via_drill", "fanout.via_drill"),
     "The drill of the via of the pin's net, the same value the router uses for that net everywhere; "
     "`fanout.via_drill` only answers for a part none of whose nets the rules know (F3)."),
    ("Fanout", "Allow via-in-pad", "--allow-via-in-pad", "off",
     ("fab.via_in_pad", "hard.hr_mfg_03.via_in_pad_allowed", "fanout.pad_web"),
     "Only where the manufacturing profile orders filled and capped vias (HR-MFG-03); the owner's word is "
     "`manufacturing:` via_in_pad of the user file. A via that does not stand in a pad keeps a web of solder mask "
     "from it (F3)."),
    ("Planes", "Net selection, layer assignments", "--plane-layers", "none", ("route.layers",),
     "pcbx power layers <project> - pcbx chooses which supply nets get a region and on which layer (F2), from "
     "the layer plan."),
    ("Planes", "Zone clearance", "--zone-clearance", "PLANE_ZONE_CLEARANCE",
     ("pref.pours.gnd_pour_clearance_mm", "hard.hr_si_04.pour_clearance_min_mm", "zone.clearance"),
     "The owner's pour clearance, never below the hard rule's; a supply region keeps the clearance of its own "
     "net (F2)."),
    ("Planes", "Min thickness", "--min-thickness", "PLANE_MIN_THICKNESS",
     ("pref.pours.zone_min_width_mm.signal_layer_gnd", "pref.pours.zone_min_width_mm.power_rail_high",
      "zone.min_thickness"),
     "The owner's least zone width by what the zone is; the fill of a supply region is no thinner than the least "
     "width of its rail, and never above 0.2 mm, so that it keeps every piece the plan lays (F2)."),
    ("Planes", "Max search radius", "--max-search-radius", "PLANE_MAX_SEARCH_RADIUS", ("code.route.power.plane_window_mm",),
     "A pad looks for its plane within this distance."),
    ("Planes", "Rip blocker nets", "--rip-blocker-nets", "off", ("recovery.limits.rip_up_depth_max",),
     "Within the recovery limits, as for every open connection."),
    ("Planes", "Max rip nets", "--max-rip-nets", "PLANE_MAX_RIP_NETS", ("recovery.limits.rip_up_depth_max",),
     "How many nets may be ripped for one open connection: the recovery limit that holds for every open "
     "connection."),
    ("Planes", "Reroute ripped nets", "--reroute-ripped-nets", "off", (),
     "Always: a net pcbx ripped is laid again or the step is taken back - no net that was connected may end "
     "open (HR-OUT-02)."),
    ("Planes", "Add GND vias", "--add-gnd-vias", "off",
     ("pref.pours.stitch_when_no_gnd_via_within_mm", "pref.routing.stitch_via_radius_mm"),
     "pcbx stitches where no ground via is within the owner's distance - last, and only into sites nothing "
     "else needs."),
    ("Planes", "GND via distance", "--gnd-via-distance", "GND_VIA_DISTANCE", ("pref.routing.stitch_via_radius_mm",),
     "The owner's radius within which a layer change of a fast net wants a ground via."),
    ("Planes", "Stitch vias, pitch", "--stitch-pitch", "STITCH_PITCH", ("pref.pours.stitch_when_no_gnd_via_within_mm",),
     "pcbx stitches by need (the distance to the next ground via), not on a fixed pitch."),
    ("Planes", "Max track width", "--max-track-width", "REPAIR_MAX_TRACK_WIDTH", ("code.route.core.max_track_mm",),
     "Wider copper than this is a pour, not a track."),
    ("Planes", "Min track width", "--min-track-width", "REPAIR_MIN_TRACK_WIDTH", ("fab.track", "route.stub_width"),
     "The profile's minimum; per net the stub width."),
    ("Planes", "Analysis grid step", "--analysis-grid-step", "REPAIR_ANALYSIS_GRID_STEP",
     ("code.route.grid.grid_step_mm", "region.margin_cells", "region.reach_max_mm"),
     "A supply region is planned on the raster of pcbx's exact distance fields - the router's own - with a cell "
     "added to the clearance between two rails of a layer (F2)."),
    ("Planes", "Voronoi seed interval", "--voronoi-seed-interval", "VORONOI_SEED_INTERVAL",
     ("region.width", "region.rips", "region.neck_mm"),
     "pcbx sets no seeds: it lays a tree per rail from the rail's own vias, every branch as wide as the current "
     "through it needs, the rails of a layer taking turns - and taking each other's branches up a bounded number of "
     "times (F2)."),
    ("Planes", "Track-via clearance", "--track-via-clearance", "PLANE_TRACK_VIA_CLEARANCE",
     ("route.clearance", "fab.hole_to_copper"),
     "The net's clearance and the profile's hole-to-copper minimum."),
    ("Planes", "Thermal relief, thermal vias", "--thermal-relief", "THERMAL_VIAS", (),
     "pcbx keeps the thermal settings of the project's zones as they are and guards two spokes of every pad in "
     "a pour."),
    ("Auto", "The plan and its checklist", "", "", (),
     "pcbx all <project> - classes, currents, layer plan, rules, placement, routing and the checks in one run; "
     "report.md is the checklist, `pcbx params` the plan's numbers."),
    ("About", "Saved settings per board", "", "", (),
     "pcbx params <project> --set KEY VALUE - the owner's values stand in <stem>.pcbx.yaml beside the project "
     "(`parameters:`), one line each; everything else is calculated again at every run."),
    ("About", "Window transparency", "", "240", (),
     "A setting of that tool's window, no value of a design: pcbx has nothing for it."),
)


def tool_defaults() -> dict:
    """{NAME: value} of the vendored tool's routing_defaults.py, read as text (pcbx.params.constants.scan). {} where the
    file is not there."""
    try:
        return {record["name"]: record["value"] for record in scan(DEFAULTS_FILE.read_text(encoding="utf-8")) if record["entries"] is None}
    except (OSError, UnicodeDecodeError):
        return {}


def table(context: Optional[Context] = None) -> List[dict]:
    """The table (see the module text). With a `context` a value that holds for every board is read and shown."""
    defaults = tool_defaults()
    by_key = {declaration.key: declaration for declaration in declared()}
    rows = []
    for tab, option, flag, default, keys, says in OPTIONS:
        counterpart = []
        for key in keys:
            declaration = by_key.get(key)
            entry = {"key": key, "declared": declaration is not None, "scope": list(declaration.scope) if declaration else []}
            if declaration is not None and not declaration.scope and context is not None:
                try:
                    record = resolve(key, context)
                    entry.update({"value": record.value, "unit": record.unit, "origin": record.origin, "reason": record.reason})
                except ParamError as error:
                    entry["error"] = str(error)
            elif declaration is not None and declaration.scope:
                entry["note"] = ANY_NET
            counterpart.append(entry)
        here = [entry for entry in counterpart if entry["declared"]]
        if here:
            kind = "value"
        elif keys and all(key.startswith(LATER) for key in keys):
            kind = "later"
        elif says.startswith("pcbx ") and says.split(" ", 2)[1] in ("route", "area", "power", "tune", "all", "params"):
            kind = "command"
        else:
            kind = "none"
        rows.append({"tab": tab, "option": option, "flag": flag,
                     "default": {"name": default, "value": defaults[default]} if default in defaults else {"value": default},
                     "kind": kind, "counterpart": counterpart, "says": says})
    return rows
