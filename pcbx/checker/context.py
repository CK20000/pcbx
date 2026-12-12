"""
pcbx.checker.context - what every check needs to know about the board it judges.

    context = Context(board_path, filled_board, drc, classes, currents, reference)
    context.board                    pcbx.board.Board of the FILLED copy KiCad judged (fills are KiCad's own)
    context.net_class(net)           class of the judge inputs (one of the eleven) or None
    context.fast_nets / signal_nets / ground_nets / supply_nets
    context.is_routed(net)           False when KiCad lists an unconnected item for the net
    context.ground_copper(layer)     filled copper of the ground zones on a layer (shapely geometry, may be empty)
    context.plane_layers             the ground plane layers: a judge input of the board (planes.json), see below
    context.neighbours(layer)        the copper layers directly above and below in the stack
    context.human(check_id, item)    the value the same check measured on the human original (reference check.json)

Definitions (ACCEPTANCE.md section 6):
  * "Fast nets" are the nets of the classes clock_crystal, high_speed and diff_pair.
  * "Ground copper" is the filled copper of a zone of a ground net (plane or pour) as KiCad filled it. Supply
    regions are not a reference.
  * A "ground plane layer" is a copper layer whose ground copper covers at least 80 % of the board outline and
    which carries at most 5 % of the board's signal track length. How this is read: ACCEPTANCE_NOTES.md N-001 -
    (1) the coverage is taken over the part of the outline where the board's own rule areas allow a copper fill
    on that layer; "signal track" = a track of a net that is not a ground net; (2) the set of plane layers is a
    JUDGE INPUT of the board, measured once on the human original (a board without human routing: on its
    benchmark input after KiCad's fill), stored in results/judge/<board>/planes.json and used unchanged for the
    human reference and every result; (3) the values measured on the judged board are reported in check.json,
    and a layer of the set that falls below the definition there is a finding (not scored through E2).
    ACCEPTANCE_NOTES.md N-001b - for the HARD RULES that give credit for a ground plane (HR-PWR-01: the plane
    beside a conductor; HR-SI-01: the reference of a fast net) a layer counts as well when the JUDGED BOARD has
    a plane there IN ONE PIECE: the largest piece of the layer's ground copper covers at least 80 % of the
    fillable outline, at most 5 % of the signal track length on the layer (Context.one_piece_planes; the set of
    both is Context.planes_union). The E-checks keep the board's set.
  * An item that cannot be measured because its net is not completely routed fails.

Uses the foundation only (pcbx.board, pcbx.geom) and the frozen limits (pcbx.checker.limits).
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .. import ROOT
from ..board import Board
from . import CheckerError, limits

SIGNAL_CLASSES = ("gate_drive", "current_sense", "analog", "clock_crystal", "high_speed", "diff_pair", "slow_digital")
POWER_CLASSES = ("gnd", "power_rail", "high_current", "switch_node")

# Ground plane layer (ACCEPTANCE.md section 6): the two numbers of the definition.
PLANE_COVERAGE_MIN = 0.80
PLANE_SIGNAL_TRACK_SHARE_MAX = 0.05
# How "covers at least 80 % of the board outline" is read: ruling N-001 of ACCEPTANCE_NOTES.md.
#   "allowed"  filled ground copper / area of the outline where the board's own rule areas allow a copper fill
#              on that layer                                                                   (the ruling)
#   "outline"  filled ground copper inside the board outline / area of the whole outline       (literal; kept
#              so that the measurement that raised the question stays reproducible: H743 In1 79.2 %)
PLANE_COVERAGE_REFERENCE = "allowed"
PLANES_FILE = "planes.json"
PINS_FILE = "pins.json"

# Part classes (the vocabulary of classes.json `parts`, 44 classes of the owner's part library) that are ICs:
# parts with supply pins that want a decoupling capacitor.
IC_CLASSES = frozenset({"mcu", "ldo", "buck", "vref", "opamp", "comparator", "rf_module", "transceiver", "memory", "logic",
                        "sensor", "driver", "gate_driver", "current_sense_amp", "oscillator", "optocoupler"})
REGULATOR_CLASSES = frozenset({"ldo", "buck", "vref"})
POWER_PIN_TYPES = frozenset({"power_in", "power_out"})

_CAP_VALUE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*([pnuµμm])(\d*)")        # '4u7': the digits follow the unit at once
_CAP_UNIT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3}


def capacitance_f(value: str) -> Optional[float]:
    """Farads of a capacitor's Value field ('100n', '4.7u', '4u7', '22u 16V X5R', '100n/100V', '14p', '0.1uF').
    None when the text names no capacitance with a unit."""
    if not value:
        return None
    match = _CAP_VALUE.match(value.replace("\u00b5", "u"))
    if not match:
        return None
    number, unit, tail = match.group(1).replace(",", "."), match.group(2), match.group(3)
    if tail and "." not in number:                      # 4u7 = 4.7 u
        number = f"{number}.{tail}"
    try:
        return float(number) * _CAP_UNIT[unit]
    except (ValueError, KeyError):
        return None

# A net is a ground net without judge inputs when its name says so (the last part of a hierarchical name).
_GROUND_NAME = re.compile(r"^(?:[ADPS]|PWR_?|SIG_?)?GND(?:[ADS12]|PWR|_?PWR|_?REF|_?SIG|_?ISO)?$|^VSS[AD]?$|^EARTH$|^0V$",
                          re.IGNORECASE)


def sha256_of(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative(path) -> Optional[str]:
    if path is None:
        return None
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def load_data(source, what: str) -> Tuple[dict, Optional[Path]]:
    """A judge input given as a dict or as the path of a JSON / YAML file -> (dict, path or None)."""
    if source is None:
        return {}, None
    if isinstance(source, dict):
        return source, None
    path = Path(source)
    if not path.is_file():
        raise CheckerError(f"{what}: no file {path}")
    try:
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in (".yaml", ".yml"):
            import yaml
            data = yaml.safe_load(text)
        else:
            data = json.loads(text)
    except (OSError, ValueError) as error:
        raise CheckerError(f"{what}: {path.name} cannot be read ({type(error).__name__})") from error
    except Exception as error:                               # yaml.YAMLError
        raise CheckerError(f"{what}: {path.name} cannot be read ({type(error).__name__})") from error
    if not isinstance(data, dict):
        raise CheckerError(f"{what}: {path.name} is not a mapping")
    return data, path


def looks_like_ground(net: str) -> bool:
    return bool(_GROUND_NAME.match(net.rsplit("/", 1)[-1]))


class Context:
    def __init__(self, board_path, filled_board=None, drc: Optional[dict] = None, classes=None, currents=None,
                 reference=None, layer_plan=None, board: Optional[Board] = None,
                 plane_coverage_reference: Optional[str] = None, planes=None, pins=None, rules_from=None):
        self.board_path = Path(board_path) if board_path is not None else None
        # the board whose project gives the rules in force: the judged board itself, or the INPUT of the run
        # that produced it (a result is judged under the rules of its input: INTERFACES 5.6)
        self.rules_path = Path(rules_from) if rules_from is not None else None
        self.filled_path = Path(filled_board) if filled_board is not None else self.board_path
        self.board: Board = board if board is not None else Board.load(self.filled_path)
        self.drc = drc or {}
        self.classes, self.classes_path = load_data(classes, "--classes")
        self.currents, self.currents_path = load_data(currents, "--currents")
        self.reference, self.reference_path = load_data(reference, "--reference")
        self.layer_plan, self.layer_plan_path = load_data(layer_plan, "--layer-plan")
        self.plane_coverage_reference = plane_coverage_reference or PLANE_COVERAGE_REFERENCE
        if planes is None and self.classes_path is not None and (self.classes_path.parent / PLANES_FILE).is_file():
            planes = self.classes_path.parent / PLANES_FILE            # the judge folder of the board
        if isinstance(planes, (list, tuple)):
            planes = {"plane_layers": list(planes)}
        self.planes, self.planes_path = load_data(planes, "--planes")
        if pins is None and self.classes_path is not None and (self.classes_path.parent / PINS_FILE).is_file():
            pins = self.classes_path.parent / PINS_FILE
        self.pins, self.pins_path = load_data(pins, "--pins")
        self.layers: List[str] = list(self.board.copper_layers)
        self._net_class: Dict[str, str] = {net: entry.get("class") for net, entry in (self.classes.get("nets") or {}).items()
                                           if isinstance(entry, dict)}
        self._pad_count: Dict[str, int] = {net: len(pads) for net, pads in self.board.net_pads().items()}
        self._ground_copper: Dict[str, object] = {}
        self._plane_layers: Optional[List[str]] = None
        self._coverage: Optional[Dict[str, dict]] = None
        self._one_piece: Optional[Dict[str, dict]] = None      # N-001b: the largest piece of ground per layer
        self._tracks: Optional[Dict[str, list]] = None
        self._vias: Optional[Dict[str, list]] = None
        self._reference_items: Optional[Dict[Tuple[str, str], dict]] = None

    # ------------------------------------------------------------------ judge inputs
    def judge_inputs(self) -> dict:
        def digest(path):
            return sha256_of(path) if path is not None else None
        return {"classes": relative(self.classes_path), "classes_sha256": digest(self.classes_path),
                "currents": relative(self.currents_path), "currents_sha256": digest(self.currents_path),
                "planes": relative(self.planes_path), "planes_sha256": digest(self.planes_path),
                "pins": relative(self.pins_path), "pins_sha256": digest(self.pins_path),
                "reference": relative(self.reference_path)}

    @property
    def has_classes(self) -> bool:
        return bool(self._net_class)

    def net_class(self, net: str) -> Optional[str]:
        return self._net_class.get(net)

    def nets_of_classes(self, class_names) -> List[str]:
        """Nets of the given classes that have at least two pads on the board (something to connect), sorted."""
        wanted = set(class_names)
        return sorted(net for net, name in self._net_class.items()
                      if name in wanted and self._pad_count.get(net, 0) >= 2)

    @property
    def fast_nets(self) -> List[str]:
        return self.nets_of_classes(limits.fast_classes())

    @property
    def signal_nets(self) -> List[str]:
        return self.nets_of_classes(SIGNAL_CLASSES)

    @property
    def ground_nets(self) -> Set[str]:
        """Ground nets: `ground_nets` and the class gnd of the judge inputs; without judge inputs, by name."""
        nets = set(self.classes.get("ground_nets") or [])
        nets.update(net for net, name in self._net_class.items() if name == "gnd")
        if not nets and not self.has_classes:
            names = set(self.board.nets()) | {zone.net for zone in self.board.copper_zones if zone.net}
            nets = {net for net in names if looks_like_ground(net)}
        return nets

    @property
    def supply_nets(self) -> Set[str]:
        nets = set(self.classes.get("supply_nets") or [])
        nets.update(net for net, name in self._net_class.items() if name in ("power_rail", "high_current"))
        return nets - self.ground_nets

    def is_signal(self, net: str) -> bool:
        name = self._net_class.get(net)
        if name is not None:
            return name in SIGNAL_CLASSES
        return net not in self.ground_nets and net not in self.supply_nets

    # ------------------------------------------------------------------ parts (classes.json `parts`, frozen)
    def part(self, ref: str) -> dict:
        return (self.classes.get("parts") or {}).get(ref) or {}

    def part_class(self, ref: str) -> str:
        return self.part(ref).get("class") or "unknown"

    def footprint(self, ref: str):
        """The footprint with this reference, or None (the first one when a reference is used twice)."""
        return self.board._by_ref.get(ref)

    def is_populated(self, ref: str) -> bool:
        fp = self.footprint(ref)
        return fp is not None and not fp.dnp

    def pin_type(self, ref: str, number: str) -> str:
        """KiCad's electrical type of a pin ('power_in', 'input', 'passive' ...): from the judge input pins.json
        (the schematic's netlist), else from the pad of the board file, else ''."""
        entry = ((self.pins.get("pins") or {}).get(ref) or {}).get(str(number))
        if entry and entry.get("type"):
            return str(entry["type"]).split("+")[0]
        fp = self.footprint(ref)
        pad = fp.pad(number) if fp is not None else None
        return (pad.pintype or "").split("+")[0] if pad is not None else ""

    def pin_name(self, ref: str, number: str) -> str:
        entry = ((self.pins.get("pins") or {}).get(ref) or {}).get(str(number))
        if entry and entry.get("name"):
            return str(entry["name"])
        fp = self.footprint(ref)
        pad = fp.pad(number) if fp is not None else None
        return pad.pinfunction if pad is not None else ""

    def is_ic(self, ref: str) -> bool:
        """A part of an IC class; a part the library does not know counts when it has a power pin."""
        name = self.part_class(ref)
        if name in IC_CLASSES:
            return True
        if name == "unknown":
            fp = self.footprint(ref)
            return fp is not None and any(self.pin_type(ref, pad.number) in POWER_PIN_TYPES for pad in fp.pads)
        return False

    @property
    def main_controller(self) -> Optional[str]:
        return self.classes.get("main_controller") or None

    def capacitor_value(self, ref: str) -> Optional[float]:
        """Farads of a capacitor: its Value field on the board; the classifier's value when that cannot be read."""
        fp = self.footprint(ref)
        value = capacitance_f(fp.value) if fp is not None else None
        if value is None:
            for entry in self.classes.get("decoupling") or []:
                if entry.get("cap") == ref and entry.get("value_f"):
                    return float(entry["value_f"])
        return value

    def capacitors_to_ground(self, net: str) -> list:
        """Populated capacitors with one pad on `net` and another on a ground net: [(footprint, pad on net)]."""
        cache = self.__dict__.setdefault("_caps_to_ground", None)
        if cache is None:
            cache = {}
            ground = self.ground_nets
            for fp in self.board.footprints:
                if fp.dnp or self.part_class(fp.ref) != "capacitor":
                    continue
                nets = {pad.net for pad in fp.pads if pad.net}
                if not (nets & ground):
                    continue
                for pad in fp.pads:
                    if pad.net and pad.net not in ground:
                        cache.setdefault(pad.net, []).append((fp, pad))
            self._caps_to_ground = cache
        return cache.get(net, [])

    # ------------------------------------------------------------------ routed or not
    @property
    def open_nets(self) -> Dict[str, int]:
        return dict(self.drc.get("unconnected_by_net") or {})

    def is_routed(self, net: str) -> bool:
        return self.open_nets.get(net, 0) == 0

    def unrouted_item(self, net: str, limit=None, unit: str = "mm") -> dict:
        """The item of a net that cannot be measured because it is not completely routed: it fails."""
        return {"item": net, "value": None, "limit": limit, "unit": unit, "pass": False,
                "note": f"not completely routed ({self.open_nets.get(net, 0)} open)"}

    # ------------------------------------------------------------------ the rules KiCad enforces on this board
    @property
    def rules(self):
        """pcbx.designrules.Rules of the judged board: its project file and custom rules (HR-TOOL-02). A board
        without a project file has KiCad's defaults."""
        if "_rules" not in self.__dict__:
            from ..project import Project
            source = self.rules_path or (self.board_path if self.board_path is not None else self.filled_path)
            self._rules = Project.open(source).rules()
        return self._rules

    # ------------------------------------------------------------------ currents (currents.json, frozen)
    def net_current(self, net: str) -> Optional[float]:
        """Amps of a net in the judge inputs, or None."""
        entry = (self.currents.get("nets") or {}).get(net)
        amps = entry.get("amps") if isinstance(entry, dict) else entry
        return float(amps) if isinstance(amps, (int, float)) and not isinstance(amps, bool) else None

    def nets_with_current(self) -> List[str]:
        """Nets of the judge inputs with a current above zero that have at least two pads on the board, sorted."""
        return sorted(net for net in (self.currents.get("nets") or {})
                      if (self.net_current(net) or 0.0) > 0.0 and self._pad_count.get(net, 0) >= 2)

    def pad_current(self, net: str, pad_name: str) -> float:
        """The current a pad can source or sink (ACCEPTANCE_NOTES N-011): its entry under `pads` of the net in
        the judge inputs; a pad without an entry counts with the net's current."""
        entry = (self.currents.get("nets") or {}).get(net)
        amps = self.net_current(net) or 0.0
        pads = entry.get("pads") if isinstance(entry, dict) else None
        if isinstance(pads, dict) and pad_name in pads and isinstance(pads[pad_name], (int, float)):
            return min(amps, max(0.0, float(pads[pad_name])))
        return amps

    # ------------------------------------------------------------------ copper of a net
    def tracks_of(self, net: str) -> list:
        if self._tracks is None:
            self._tracks = {}
            for track in self.board.tracks:
                self._tracks.setdefault(track.net, []).append(track)
        return self._tracks.get(net, [])

    def vias_of(self, net: str) -> list:
        if self._vias is None:
            self._vias = {}
            for via in self.board.vias:
                self._vias.setdefault(via.net, []).append(via)
        return self._vias.get(net, [])

    # ------------------------------------------------------------------ stack
    def neighbours(self, layer: str) -> List[str]:
        """The copper layers directly above and below `layer` in the stack (one for an outer layer; on a
        2-layer board: the other side)."""
        if layer not in self.layers:
            return []
        index = self.layers.index(layer)
        return [self.layers[i] for i in (index - 1, index + 1) if 0 <= i < len(self.layers)]

    def is_inner(self, layer: str) -> bool:
        return layer in self.layers and layer not in (self.layers[0], self.layers[-1])

    # ------------------------------------------------------------------ ground copper and planes
    def ground_copper(self, layer: str):
        """Filled copper of every ground-net zone on a layer, as KiCad filled it (prepared for fast tests)."""
        if layer not in self._ground_copper:
            ground = self.ground_nets
            fills = []
            for zone in self.board.copper_zones:
                if zone.net in ground and layer in zone.layers:
                    fill = zone.fill(layer)
                    if not fill.is_empty:
                        fills.append(fill)
            copper = unary_union(fills) if fills else Polygon()
            if not copper.is_valid:
                copper = copper.buffer(0)
            shapely.prepare(copper)
            self._ground_copper[layer] = copper
        return self._ground_copper[layer]

    @property
    def has_ground_zone(self) -> bool:
        ground = self.ground_nets
        return any(zone.net in ground for zone in self.board.copper_zones)

    def track_length_not_ground(self, layer: Optional[str] = None) -> float:
        """Length of the tracks of nets that are not ground nets: the "signal tracks" of the plane definition."""
        ground = self.ground_nets
        return sum(track.length for track in self.board.tracks
                   if (layer is None or track.layer == layer) and track.net not in ground)

    def fillable_outline(self, layer: str):
        """The part of the board outline where the board's own rule areas allow a copper fill on `layer` (N-001 (1)):
        the outline less every rule area of the layer that forbids a copper pour. The outline itself without one."""
        outline = self.board.outline
        forbidden = [zone.outline for zone in self.board.keepouts
                     if layer in zone.active_layers and (zone.keepout or {}).get("copperpour") == "not_allowed"]
        return outline.difference(unary_union(forbidden)) if forbidden else outline

    def coverage(self) -> Dict[str, dict]:
        """MEASURED on this board, per copper layer: share of the board outline under ground copper (of the whole
        outline and of the part where a copper fill is allowed), share of the board's signal track length on
        the layer, and whether the layer meets the definition of a ground plane layer here."""
        if self._coverage is None:
            outline = self.board.outline
            total_tracks = self.track_length_not_ground()
            result: Dict[str, dict] = {}
            for layer in self.layers:
                entry = {"ground_share_of_outline": 0.0, "ground_share_of_allowed": 0.0, "signal_track_share": 0.0,
                         "ground_mm2": 0.0, "plane": False}
                copper = self.ground_copper(layer)
                if outline is not None and outline.area > 0 and not copper.is_empty:
                    inside = copper.intersection(outline)
                    entry["ground_mm2"] = round(inside.area, 3)
                    entry["ground_share_of_outline"] = inside.area / outline.area
                    allowed = self.fillable_outline(layer)
                    if allowed.area > 0:
                        entry["ground_share_of_allowed"] = copper.intersection(allowed).area / allowed.area
                if total_tracks > 0:
                    entry["signal_track_share"] = self.track_length_not_ground(layer) / total_tracks
                share = entry["ground_share_of_allowed" if self.plane_coverage_reference == "allowed"
                              else "ground_share_of_outline"]
                entry["plane"] = bool(share >= PLANE_COVERAGE_MIN
                                      and entry["signal_track_share"] <= PLANE_SIGNAL_TRACK_SHARE_MAX)
                result[layer] = entry
            self._coverage = result
        return self._coverage

    def measured_plane_layers(self) -> List[str]:
        """The layers that meet the definition of a ground plane layer ON THIS BOARD, in stack order."""
        return [layer for layer, entry in self.coverage().items() if entry["plane"]]

    def one_piece_planes(self) -> Dict[str, dict]:
        """ACCEPTANCE_NOTES N-001b (b): the ground planes the JUDGED BOARD has, measured on this board as KiCad filled
        it - the LARGEST piece of the layer's ground copper covers at least 80 % of the fillable outline (N-001 (1)),
        and the layer carries at most 5 % of the board's signal track length. Per copper layer:
            {"pieces":               how many pieces the ground copper of the layer has,
             "largest_piece_share":  the share of the fillable outline under the largest of them (of the whole
                                     outline when the coverage is read that way, PLANE_COVERAGE_REFERENCE),
             "largest_piece_mm2":    the area of that piece inside the board outline,
             "signal_track_share":   as coverage() has it,
             "plane":                both numbers are met}
        coverage() asks the first number of ALL the ground copper of a layer - the definition the board's set is
        measured with (N-001), which stays. 80 % of ground in several pieces is a plane there and none here: a
        conductor beside it has no plane under it where the gaps are, and a fast net no unbroken reference.
        A board model without fill measures no piece."""
        if self._one_piece is None:
            shares = self.coverage()
            outline = self.board.outline
            result: Dict[str, dict] = {}
            for layer in self.layers:
                entry = {"pieces": 0, "largest_piece_share": 0.0, "largest_piece_mm2": 0.0,
                         "signal_track_share": float((shares.get(layer) or {}).get("signal_track_share", 0.0)),
                         "plane": False}
                copper = self.ground_copper(layer)
                if outline is not None and outline.area > 0 and not copper.is_empty:
                    pieces = sorted((piece for piece in getattr(copper, "geoms", [copper])
                                     if piece.geom_type == "Polygon" and not piece.is_empty), key=lambda piece: -piece.area)
                    entry["pieces"] = len(pieces)
                    over = self.fillable_outline(layer) if self.plane_coverage_reference == "allowed" else outline
                    best, best_area = None, 0.0
                    for piece in pieces:
                        if piece.area <= best_area:
                            break                             # sorted by area: no later piece covers more than this
                        area = piece.intersection(over).area
                        if area > best_area:
                            best, best_area = piece, area
                    if best is not None and over.area > 0:
                        entry["largest_piece_share"] = best_area / over.area
                        entry["largest_piece_mm2"] = round(best.intersection(outline).area, 3)
                entry["plane"] = bool(entry["largest_piece_share"] >= PLANE_COVERAGE_MIN
                                      and entry["signal_track_share"] <= PLANE_SIGNAL_TRACK_SHARE_MAX)
                result[layer] = entry
            self._one_piece = result
        return self._one_piece

    @property
    def planes_from_judge_input(self) -> bool:
        return isinstance(self.planes.get("plane_layers"), list)

    @property
    def plane_layers(self) -> List[str]:
        """The ground plane layers the checks use: the set of the judge input planes.json when there is one
        (N-001: fixed per board), otherwise what this board itself measures."""
        if self._plane_layers is None:
            if self.planes_from_judge_input:
                wanted = set(self.planes["plane_layers"])
                self._plane_layers = [layer for layer in self.layers if layer in wanted]
            else:
                self._plane_layers = self.measured_plane_layers()
        return self._plane_layers

    @property
    def planes_free(self) -> bool:
        """May a ground plane layer of this board FREE the layers below it under a crystal (HR-SI-06, E5 b)? The
        judge's own set does (N-001). The set an engine hands in for its own call of the gate does not -
        `planes={"plane_layers": [...], "frees": False}`, the layers its layer plan committed to (N-028, D-194): no
        engine frees a layer."""
        return self.planes.get("frees", True) is not False

    @property
    def width_planes(self) -> List[str]:
        """The ground plane layers a conductor's width may count on (the plane factor of IPC-2152, N-010). The plane
        set of the checks - but in an engine's own call (`"frees": False`) ONLY the layers the engine names under
        `"width_planes"`: the planes its rules.json sized its widths with. A layer the plan merely committed to (a
        pour side that a signal layer names as its reference) gives no factor, and a call that names none gets none -
        the call never asks less width than the engine's own rules did, and never grants a factor the benchmark's
        judge, whose set comes from planes.json, may not give (BUILDER-A's finding of 2026-12-02, D-190)."""
        if self.planes.get("frees", True) is False:
            named = self.planes.get("width_planes")
            wanted = set(named) if isinstance(named, (list, tuple)) else set()
            return [layer for layer in self.layers if layer in wanted]
        return list(self.plane_layers)

    def has_plane_neighbour(self, layer: str) -> bool:
        planes = set(self.plane_layers)
        return any(other in planes for other in self.neighbours(layer))

    @property
    def planes_union(self) -> List[str]:
        """ACCEPTANCE_NOTES N-001b: the ground plane layers the HARD RULES that give credit for a plane count -
        HR-PWR-01 (the plane beside a conductor) and HR-SI-01 (the reference of a fast net): the board's set
        (plane_layers, N-001) and every layer that is a ground plane on the judged board in one piece
        (one_piece_planes), in stack order. The union only ever adds a layer: a layer of the board's set that the
        judged board takes below the definition stays in it (and is a finding, planes_report). The E-checks keep the
        board's set. An engine's own call of the gate (`"frees": False`) is no part of N-001b: its list is taken as
        it is handed in, nothing is added."""
        if self.planes.get("frees", True) is False:
            return list(self.plane_layers)
        wanted = set(self.plane_layers) | {layer for layer, entry in self.one_piece_planes().items() if entry["plane"]}
        return [layer for layer in self.layers if layer in wanted]

    @property
    def planes_only_of_the_result(self) -> List[str]:
        """The layers of planes_union that the board's set does not have: the planes only the judged board has."""
        own = set(self.plane_layers)
        return [layer for layer in self.planes_union if layer not in own]

    def with_the_union(self) -> "Context":
        """ACCEPTANCE_NOTES N-001b: this judged board read with planes_union as its plane set - what HR-PWR-01 asks
        the plane beside a conductor of (checks_current.plane_of / required_width read Context.width_planes). It is
        this very Context when the judged board has no plane beyond the board's set, so nothing can move there.
        Otherwise a second reading of the same board: the same board model, copper and judge inputs, with its own
        widths and its own copper graphs (the necks a graph keeps are measured against the width a current needs).
        The area of a plane only the judged board has is the area of its largest piece, as measured here."""
        added = self.planes_only_of_the_result
        if not added:
            return self
        if "_with_the_union" not in self.__dict__:
            measured = self.one_piece_planes()
            layers = dict(self.planes.get("layers") or {})
            for layer in added:
                layers[layer] = dict(layers.get(layer) or {}, ground_mm2=measured[layer]["largest_piece_mm2"])
            other = copy.copy(self)
            other.planes = dict(self.planes, plane_layers=list(self.planes_union), layers=layers)
            other._plane_layers = None
            for name in ("_required_width", "_copper_graphs", "_with_the_union"):
                other.__dict__.pop(name, None)
            self.__dict__["_with_the_union"] = other
        return self.__dict__["_with_the_union"]

    def planes_document(self, board_name: str, measured_on: str, kind: str) -> dict:
        """The content of results/judge/<board>/planes.json when THIS board is the one the set is measured on
        (the human original, or the benchmark input after KiCad's fill for a board without human routing)."""
        layers = {layer: {"ground_share_of_outline": round(entry["ground_share_of_outline"], 4),
                          "ground_share_of_fillable": round(entry["ground_share_of_allowed"], 4),
                          "signal_track_share": round(entry["signal_track_share"], 4),
                          "ground_mm2": entry["ground_mm2"], "plane": entry["plane"]}
                  for layer, entry in self.coverage().items()}
        return {"schema": 1, "board": board_name, "measured_on": measured_on, "kind": kind,
                "ground_nets": sorted(self.ground_nets),
                "definition": {"ground_share_min": PLANE_COVERAGE_MIN, "signal_track_share_max": PLANE_SIGNAL_TRACK_SHARE_MAX,
                               "area": "the part of the board outline where the board's own rule areas allow a "
                                       "copper fill on the layer (ACCEPTANCE_NOTES.md N-001)",
                               "signal_track": "a track of a net that is not a ground net"},
                "outline_mm2": round(self.board.outline.area, 3) if self.board.outline is not None else None,
                "layers": layers, "plane_layers": self.measured_plane_layers()}

    def planes_report(self, union: bool = False) -> dict:
        """For check.json (N-001, point 3): the set in force, where it comes from, the values measured on the
        judged board for every layer, and the layers of the set that fall below the definition here.
        `union=True` (the `planes` of check.json; ACCEPTANCE_NOTES N-001b) adds `union`: the set the two hard rules
        that give credit for a plane are judged with, `union_adds`: the layers of it only the judged board has, and
        `pieces_here`: per layer the pieces of its ground copper and the share of the largest. Without it the report
        is what the entry of E2 carries, unchanged."""
        measured = self.coverage()
        below = [layer for layer in self.plane_layers if not measured[layer]["plane"]]
        findings = [f"{layer}: a ground plane layer of the board's judge input, but on this board ground covers "
                    f"{100 * measured[layer]['ground_share_of_allowed']:.1f} % of the fillable outline and the layer "
                    f"carries {100 * measured[layer]['signal_track_share']:.1f} % of the signal track length"
                    for layer in below]
        report = {"plane_layers": list(self.plane_layers),
                  "source": relative(self.planes_path) if self.planes_path is not None else (
                      "given" if self.planes_from_judge_input else "measured on the judged board (no judge input planes.json)"),
                  "measured_here": {layer: {"ground_share_of_outline": round(entry["ground_share_of_outline"], 4),
                                            "ground_share_of_fillable": round(entry["ground_share_of_allowed"], 4),
                                            "signal_track_share": round(entry["signal_track_share"], 4),
                                            "meets_definition": entry["plane"]}
                                    for layer, entry in measured.items()},
                  "below_definition": below, "findings": findings}
        if union:
            # N-001b: the planes the judged board has in one piece, and the set HR-PWR-01 and HR-SI-01 are judged with
            report["union"] = list(self.planes_union)
            report["union_adds"] = list(self.planes_only_of_the_result)
            report["pieces_here"] = {layer: {"ground_pieces": entry["pieces"],
                                             "largest_piece_share": round(entry["largest_piece_share"], 4),
                                             "largest_piece_mm2": entry["largest_piece_mm2"],
                                             "plane_in_one_piece": entry["plane"]}
                                     for layer, entry in self.one_piece_planes().items()}
            report["union_is"] = ("the board's set and every layer that is a ground plane on the judged board in one piece "
                                  "(pieces_here) - the set HR-PWR-01 and HR-SI-01 are judged with (ACCEPTANCE_NOTES N-001b); "
                                  "the E-checks keep plane_layers")
        return report

    # ------------------------------------------------------------------ the human reference
    def human(self, check_id: str, item: str, key: str = "value"):
        """What the same check measured for the same item on the human original, or None (no reference given,
        the board has no human routing, or the human layout could not be measured there)."""
        if self._reference_items is None:
            self._reference_items = {}
            for check in self.reference.get("checks", []) if self.reference else []:
                for entry in check.get("items", []):
                    self._reference_items[(check.get("id"), entry.get("item"))] = entry
        entry = self._reference_items.get((check_id, item))
        return None if entry is None else entry.get(key)

    @property
    def has_reference(self) -> bool:
        return bool(self.reference)
