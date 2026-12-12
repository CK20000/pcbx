"""
pcbx.area.model - what an area IS: a polygon on the board, a layer set, the selected parts - and its JSON.

    one = Area("power", polygon=[(10, 10), (40, 10), (40, 30), (10, 30)], layers=["F.Cu", "B.Cu"],
               parts=["C301", "U301"], selection={"blocks": ["U301_buck"]})
    one.shape()                               # shapely polygon, board coordinates (mm, Y down)
    one.problems(board=board, known=keys)     # [] when the area can be used; else one sentence per fault
    data = one.to_dict(); Area.from_dict(data) == one           # the round trip (task A-101)

    areas = AreaSet("H743_FC", [one])         # the areas of one board: <stem>.pcbx_areas.json beside the project
    areas.save(path); AreaSet.load(path); areas.problems(board=board, known=keys)

    from_rule_areas(board)                    # areas the board carries as KiCad rule areas named `pcbx:<id>`
    rule_area_expr(one)                       # the same area as the (zone ...) KiCad 9 writes for a rule area

The JSON of one area (swarm/INTERFACES.md section A):

    {"schema": 1, "id": "power", "name": "Power corner",
     "polygon": [[10, 10], [40, 10], [40, 30], [10, 30]], "holes": [],
     "layers": ["F.Cu", "B.Cu"], "sides": ["F"],
     "parts": ["C301", "U301"],                                  part keys of pcbx.area.select.Index
     "selection": {"blocks": ["U301_buck"], "sheets": [], "refs": [], "symbols": [], "component_classes": []},
     "source": {"kind": "json"},                                 or {"kind": "kicad_rule_area", "uuid", "name"}
     "reservations": {"channels": [], "via_sites": []},          task A-105: kept free BEFORE the proof
     "pins": [],                                                 task A-104: the boundary pins of a proven area
     "proof": null,                                              task A-103: what the proof found
     "locked": false}

THE NATIVE FORM in KiCad 9 is a rule area with a placement source - read from a board KiCad 9.0.6 itself saved
(pcbx/tests/fixtures/a/rule_areas.kicad_pcb, made through pcbnew's ZONE.SetRuleAreaPlacement...):

    (zone (net 0) (net_name "") (layers "F.Cu" "B.Cu") (uuid "...") (name "pcbx:power") (hatch edge 0.5)
      (connect_pads (clearance 0)) (min_thickness 0.25) (filled_areas_thickness no)
      (keepout (tracks allowed) (vias allowed) (pads allowed) (copperpour allowed) (footprints allowed))
      (placement (enabled yes) (sheetname "/Power/"))            or (component_class "name"); off: (enabled no)
      (fill (thermal_gap 0.5) (thermal_bridge_width 0.5)) (polygon (pts (xy 10 10) ...)))

KiCad can hold ONE sheet or ONE component class per rule area. Everything else an area carries - several blocks
or sheets, picked parts, reservations, proof, pins - lives in the JSON file, under the same id.

Units: millimetres, KiCad's board coordinates (Y down), KiCad's layer names. Coordinates are kept at KiCad's own
resolution of one nanometre (six decimals of a millimetre), so that JSON, board file and model agree to the digit.
"""
from __future__ import annotations

import json
import re
import uuid as uuid_module
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from shapely.geometry import Polygon

from ..sexpr import Q

SCHEMA = 1
COORD_DIGITS = 6                    # KiCad stores a board in nanometres: 1e-6 mm is its last digit
ID_FORM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,39}$")     # an id is a file-safe word: it names files and rule areas
RULE_AREA_PREFIX = "pcbx:"          # a KiCad rule area named `pcbx:<id>` is the area <id>
SELECTION_KEYS = ("blocks", "sheets", "refs", "symbols", "component_classes")
SIDES = ("F", "B")
# the name space of the uuid a rule area gets when pcbx writes an area that has none yet: the same id on the same
# board always gives the same uuid (no randomness in a result)
UUID_NAMESPACE = uuid_module.uuid5(uuid_module.NAMESPACE_URL, "https://github.com/CK20000/pcbx/area")
# what KiCad 9.0.6 itself writes into a new rule area; none of them does anything there (a rule area makes no copper)
KICAD_RULE_AREA_DEFAULTS = {"hatch_pitch": 0.5, "min_thickness": 0.25, "thermal_gap": 0.5, "thermal_bridge_width": 0.5}

Point = Tuple[float, float]


class AreaError(ValueError):
    """An area, an area file or a selection that cannot be used (the message says what and where)."""


def natural_key(text: str) -> Tuple[str, int, str]:
    """Sort key that puts C2 before C10 and keeps 'R1#2' behind 'R1': (letters, number, the rest)."""
    match = re.match(r"^([^0-9]*)(\d*)(.*)$", str(text))
    return match.group(1), int(match.group(2) or -1), match.group(3)


def _ring(points: Iterable[Sequence[float]], what: str) -> List[Point]:
    """A point list as a ring without its closing point, at KiCad's resolution."""
    ring: List[Point] = []
    for point in points:
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError) as error:
            raise AreaError(f"{what}: {point!r} is not a point [x, y] in mm") from error
        pair = (round(x, COORD_DIGITS) + 0.0, round(y, COORD_DIGITS) + 0.0)       # + 0.0: no '-0.0' in a file
        if not ring or pair != ring[-1]:
            ring.append(pair)
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring.pop()
    return ring


def _words(values, what: str) -> List[str]:
    if values is None:
        return []
    if isinstance(values, str):
        raise AreaError(f"{what} is a list of names, not the text {values!r}")
    return [str(value) for value in values]


def _unique(values: Iterable[str]) -> List[str]:
    seen, out = set(), []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


class Area:
    """One area: where (polygon, holes, layers, sides), what (parts and the selection that named them), and what
    the later stages write into it (reservations, pins, proof, locked)."""

    def __init__(self, id: str, polygon: Iterable[Sequence[float]], layers: Iterable[str],
                 parts: Iterable[str] = (), *, name: str = "", holes: Iterable[Iterable[Sequence[float]]] = (),
                 sides: Optional[Iterable[str]] = None, selection: Optional[dict] = None,
                 source: Optional[dict] = None, reservations: Optional[dict] = None,
                 pins: Optional[List[dict]] = None, proof: Optional[dict] = None, locked: bool = False):
        self.id = str(id)
        self.name = str(name or "")
        self.polygon = _ring(polygon, f"area {self.id}: polygon")
        self.holes = [_ring(hole, f"area {self.id}: hole") for hole in holes]
        self.layers = _unique(_words(layers, f"area {self.id}: layers"))
        # where the parts may stand: the outer layers among the area's layers, unless it is said
        if sides is None:
            sides = [side for side in SIDES if f"{side}.Cu" in self.layers]
        self.sides = _unique(_words(sides, f"area {self.id}: sides"))
        self.parts = sorted(_unique(_words(parts, f"area {self.id}: parts")), key=natural_key)
        chosen = dict(selection or {})
        unknown = sorted(set(chosen) - set(SELECTION_KEYS))
        if unknown:
            raise AreaError(f"area {self.id}: selection has no source {', '.join(unknown)} "
                            f"(the sources are {', '.join(SELECTION_KEYS)})")
        self.selection = {key: _unique(_words(chosen.get(key), f"area {self.id}: selection.{key}"))
                          for key in SELECTION_KEYS}
        self.source = dict(source) if source else {"kind": "json"}
        kept = dict(reservations or {})
        self.reservations = {"channels": list(kept.get("channels") or []), "via_sites": list(kept.get("via_sites") or [])}
        self.pins = list(pins or [])
        self.proof = dict(proof) if proof else None
        self.locked = bool(locked)

    # ------------------------------------------------------------------ geometry
    def shape(self) -> Polygon:
        """The area as a shapely polygon with its holes (board coordinates). AreaError when it is none."""
        if len(self.polygon) < 3:
            raise AreaError(f"area {self.id}: a polygon needs three corners, this one has {len(self.polygon)}")
        return Polygon(self.polygon, [hole for hole in self.holes if len(hole) >= 3])

    def bounds(self) -> Tuple[float, float, float, float]:
        return self.shape().bounds

    # ------------------------------------------------------------------ checks
    def problems(self, board=None, known: Optional[Iterable[str]] = None) -> List[str]:
        """What keeps this area from being used, one sentence each ([] = nothing). With a `board` the layers and
        the outline are asked too; with `known` (the part keys of the board's index) the parts."""
        found: List[str] = []
        if not ID_FORM.match(self.id):
            found.append(f"area {self.id!r}: an id is 1 to 40 letters, digits, '_', '.', '-' and starts with a "
                         f"letter or digit")
        if len(self.polygon) < 3:
            found.append(f"area {self.id}: a polygon needs three corners, this one has {len(self.polygon)}")
        else:
            shape = self.shape()
            if not shape.is_valid:
                found.append(f"area {self.id}: the polygon crosses itself or a hole leaves it")
            elif shape.area <= 0.0:
                found.append(f"area {self.id}: the polygon encloses no area")
        if not self.layers:
            found.append(f"area {self.id}: no layer is named")
        for layer in self.layers:
            if not layer.endswith(".Cu"):
                found.append(f"area {self.id}: {layer} is no copper layer")
        if self.parts and not self.sides:
            found.append(f"area {self.id}: it has parts and no side for them (F.Cu or B.Cu among its layers)")
        for side in self.sides:
            if side not in SIDES:
                found.append(f"area {self.id}: side {side!r} is neither F nor B")
            elif f"{side}.Cu" not in self.layers:
                found.append(f"area {self.id}: parts may stand on side {side}, but {side}.Cu is not among its layers")
        if board is not None:
            for layer in self.layers:
                if layer.endswith(".Cu") and layer not in board.copper_layers:
                    found.append(f"area {self.id}: the board has no layer {layer} "
                                 f"(it has {', '.join(board.copper_layers)})")
            outline = board.outline
            if outline is not None and len(self.polygon) >= 3 and self.shape().is_valid:
                inside = self.shape().intersection(outline).area
                if inside <= 0.0:
                    found.append(f"area {self.id}: the polygon lies outside the board")
        if known is not None:
            keys = set(known)
            missing = [part for part in self.parts if part not in keys]
            if missing:
                found.append(f"area {self.id}: the board has no part {', '.join(missing[:8])}"
                             f"{' ...' if len(missing) > 8 else ''}")
        return found

    def check(self, board=None, known: Optional[Iterable[str]] = None) -> "Area":
        found = self.problems(board=board, known=known)
        if found:
            raise AreaError("; ".join(found))
        return self

    # ------------------------------------------------------------------ JSON
    def to_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "id": self.id,
            "name": self.name,
            "polygon": [[x, y] for x, y in self.polygon],
            "holes": [[[x, y] for x, y in hole] for hole in self.holes],
            "layers": list(self.layers),
            "sides": list(self.sides),
            "parts": list(self.parts),
            "selection": {key: list(self.selection[key]) for key in SELECTION_KEYS},
            "source": dict(self.source),
            "reservations": {"channels": list(self.reservations["channels"]),
                             "via_sites": list(self.reservations["via_sites"])},
            "pins": list(self.pins),
            "proof": dict(self.proof) if self.proof else None,
            "locked": self.locked,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Area":
        if not isinstance(data, dict):
            raise AreaError(f"an area is a JSON object, not {type(data).__name__}")
        schema = data.get("schema", SCHEMA)
        if schema != SCHEMA:
            raise AreaError(f"area {data.get('id', '?')}: schema {schema!r} is not the schema {SCHEMA} this pcbx reads")
        for key in ("id", "polygon", "layers"):
            if key not in data:
                raise AreaError(f"area {data.get('id', '?')}: '{key}' is missing")
        return cls(data["id"], data["polygon"], data["layers"], data.get("parts") or (), name=data.get("name", ""),
                   holes=data.get("holes") or (), sides=data.get("sides"), selection=data.get("selection"),
                   source=data.get("source"), reservations=data.get("reservations"), pins=data.get("pins"),
                   proof=data.get("proof"), locked=bool(data.get("locked", False)))

    def __eq__(self, other) -> bool:
        return isinstance(other, Area) and self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return (f"Area({self.id!r}, {len(self.polygon)} corners, {'/'.join(self.layers)}, {len(self.parts)} parts"
                f"{', locked' if self.locked else ''})")


class AreaSet:
    """The areas of one board, as they stand in <stem>.pcbx_areas.json beside the project."""
    FILE_SUFFIX = ".pcbx_areas.json"

    def __init__(self, board: str, areas: Iterable[Area] = ()):
        self.board = str(board)
        self.areas: List[Area] = list(areas)

    @classmethod
    def path_for(cls, project) -> Path:
        """Where the areas of a pcbx.project.Project are kept: beside its board, under the board's name."""
        return Path(project.dir) / f"{project.name}{cls.FILE_SUFFIX}"

    def area(self, area_id: str) -> Area:
        for one in self.areas:
            if one.id == area_id:
                return one
        raise AreaError(f"there is no area {area_id!r} (areas: {', '.join(one.id for one in self.areas) or 'none'})")

    def ids(self) -> List[str]:
        return [one.id for one in self.areas]

    def problems(self, board=None, known: Optional[Iterable[str]] = None) -> List[str]:
        """Faults of the areas themselves and between them: an id used twice, a part in two areas, two areas
        that overlap on a layer they share (each area is proven and locked on its own ground)."""
        found: List[str] = []
        keys = list(known) if known is not None else None
        seen: Dict[str, int] = {}
        for one in self.areas:
            found.extend(one.problems(board=board, known=keys))
            seen[one.id] = seen.get(one.id, 0) + 1
        for area_id, count in seen.items():
            if count > 1:
                found.append(f"the id {area_id} is used by {count} areas")
        owner: Dict[str, str] = {}
        for one in self.areas:
            for part in one.parts:
                if part in owner and owner[part] != one.id:
                    found.append(f"part {part} is in area {owner[part]} and in area {one.id}")
                owner.setdefault(part, one.id)
        usable = [one for one in self.areas if len(one.polygon) >= 3 and one.shape().is_valid]
        for index, first in enumerate(usable):
            for second in usable[index + 1:]:
                shared = [layer for layer in first.layers if layer in second.layers]
                if shared and first.shape().intersection(second.shape()).area > 0.0:
                    found.append(f"areas {first.id} and {second.id} overlap on {', '.join(shared)}")
        return found

    def check(self, board=None, known: Optional[Iterable[str]] = None) -> "AreaSet":
        found = self.problems(board=board, known=known)
        if found:
            raise AreaError("; ".join(found))
        return self

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "board": self.board, "areas": [one.to_dict() for one in self.areas]}

    @classmethod
    def from_dict(cls, data: dict) -> "AreaSet":
        if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
            raise AreaError("an area file is a JSON object with a list 'areas'")
        if data.get("schema", SCHEMA) != SCHEMA:
            raise AreaError(f"the area file has schema {data.get('schema')!r}, this pcbx reads schema {SCHEMA}")
        return cls(data.get("board", ""), [Area.from_dict(entry) for entry in data["areas"]])

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dumps(self.to_dict()), encoding="utf-8", newline="\n")
        return path

    @classmethod
    def load(cls, path) -> "AreaSet":
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise AreaError(f"the area file {path} cannot be read: {error}") from error
        except ValueError as error:
            raise AreaError(f"the area file {path} is not JSON: {error}") from error
        return cls.from_dict(data)

    def __eq__(self, other) -> bool:
        return isinstance(other, AreaSet) and self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return f"AreaSet({self.board!r}, {len(self.areas)} areas)"


def dumps(data) -> str:
    """The text of an area document: the same data always gives the same bytes (keys in the order they were
    written, one blank of indent, a line end at the end)."""
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


# ============================================================================================= KiCad's own form
def _placement_of(zone) -> Tuple[bool, str, str]:
    """(enabled, sheet name, component class) of a rule area's placement source ('' where KiCad wrote none)."""
    node = zone.node.child("placement")
    if node is None:
        return False, "", ""
    return (node.value("enabled", "no") == "yes", node.value("sheetname", "") or "",
            node.value("component_class", "") or "")


def from_rule_areas(board, prefix: str = RULE_AREA_PREFIX) -> List[Area]:
    """The areas a board carries as KiCad rule areas whose name starts with `prefix` (in the file's order).

    Polygon and layers are the rule area's; a placement source that is switched on names the sheet (or the
    component class) whose parts belong to it - `selection`, to be resolved by pcbx.area.select.Index. The parts
    themselves are not read here: a rule area does not list them."""
    found: List[Area] = []
    for zone in board.zones:
        if zone.keepout is None or zone.footprint is not None or not (zone.name or "").startswith(prefix):
            continue
        rings = [ring for ring in zone.outline_pts if len(ring) >= 3]
        if not rings:
            raise AreaError(f"rule area {zone.name}: no polygon")
        outer = Polygon(rings[0])
        holes = []
        for ring in rings[1:]:
            if not outer.contains(Polygon(ring)):
                raise AreaError(f"rule area {zone.name}: a second outline lies outside the first - an area is ONE polygon")
            holes.append(ring)
        enabled, sheet, component_class = _placement_of(zone)
        selection = {}
        if enabled and sheet:
            selection["sheets"] = [sheet]
        if enabled and component_class:
            selection["component_classes"] = [component_class]
        area_id = zone.name[len(prefix):] or zone.uuid
        found.append(Area(area_id, rings[0], zone.layers, name=zone.name, holes=holes, selection=selection,
                          source={"kind": "kicad_rule_area", "uuid": zone.uuid, "name": zone.name}))
    return found


def rule_area_expr(area: Area, board_name: str = "", prefix: str = RULE_AREA_PREFIX) -> list:
    """The area as the nested list of a KiCad 9 rule area - for pcbx.sexpr.build, token for token what KiCad
    9.0.6 writes (see the module text). The placement source is switched on when the selection is exactly one
    sheet or exactly one component class: that is all a rule area can say."""
    sheets, classes = area.selection["sheets"], area.selection["component_classes"]
    others = any(area.selection[key] for key in ("blocks", "refs", "symbols"))
    if len(sheets) == 1 and not classes and not others:
        placement = ["placement", ["enabled", "yes"], ["sheetname", Q(sheets[0])]]
    elif len(classes) == 1 and not sheets and not others:
        placement = ["placement", ["enabled", "yes"], ["component_class", Q(classes[0])]]
    else:
        placement = ["placement", ["enabled", "no"], ["sheetname", Q("")]]
    known = area.source.get("uuid") if area.source.get("kind") == "kicad_rule_area" else None
    zone_uuid = known or str(uuid_module.uuid5(UUID_NAMESPACE, f"{board_name}/{area.id}"))
    defaults = KICAD_RULE_AREA_DEFAULTS
    rings = [area.polygon] + [hole for hole in area.holes if len(hole) >= 3]
    return (["zone", ["net", 0], ["net_name", Q("")], ["layers"] + [Q(layer) for layer in area.layers],
             ["uuid", Q(zone_uuid)], ["name", Q(prefix + area.id)], ["hatch", "edge", defaults["hatch_pitch"]],
             ["connect_pads", ["clearance", 0]], ["min_thickness", defaults["min_thickness"]],
             ["filled_areas_thickness", "no"],
             ["keepout", ["tracks", "allowed"], ["vias", "allowed"], ["pads", "allowed"], ["copperpour", "allowed"],
              ["footprints", "allowed"]],
             placement,
             ["fill", ["thermal_gap", defaults["thermal_gap"]],
              ["thermal_bridge_width", defaults["thermal_bridge_width"]]]]
            + [["polygon", ["pts"] + [["xy", x, y] for x, y in ring]] for ring in rings])


# ============================================================================================= the area's own rule area
# D-040: A RULE AREA DRAWN WITH KiCad's DEFAULTS IS A VALID AREA. A new rule area of KiCad 9 forbids tracks, vias and
# pads (pcbnew.ZONE + SetIsRuleArea(True) saves `(keepout (tracks not_allowed) (vias not_allowed) (pads not_allowed)
# (copperpour allowed) (footprints allowed))`, and the dialog `Add Rule Area` starts from the same settings); the
# owner must not have to untick anything. The rule area that IS the area is therefore no keep-out for its own run:
# in the working copy of a command that places, proves or joins the area these three words are set to `allowed`
# BEFORE anything reads the board - the placement model, the router, what stands at the edge and KiCad's DRC all
# read the same file - and the board the command writes carries them (a rule area that forbids tracks cannot hold a
# routed block: KiCad's DRC would refuse every pad and every track in it). What else the rule area forbids (copper
# pours, footprints) is the owner's own word and stays.
OWN_FLAGS = ("tracks", "vias", "pads")


def copper_on_the_ground(board, area: "Area") -> Optional[dict]:
    """The copper that lies on an area's ground AS THE BOARD CAME (task A-135: the owner's own boards as they stand -
    placed and routed): every track on one of the area's layers that runs over its polygon, every via on the polygon
    whose span meets one of those layers. -> {"tracks": n, "vias": n, "nets": [names]}; None where there is none - a
    command says the key only where the board came with copper there, every other document is the bytes it was.
    `area place` moves no copper with a part and `area prove` reads only the copper it lays itself: both say this
    count where it explains what they could not do (pcbx.area.cli)."""
    from shapely.geometry import LineString
    from shapely.geometry import Point as Spot
    from shapely.prepared import prep
    ground = prep(area.shape())
    layers = set(area.layers)
    tracks = [track for track in board.tracks if track.layer in layers and ground.intersects(LineString(track.points))]
    vias = [via for via in board.vias if layers.intersection(via.layers) and ground.intersects(Spot(via.pos))]
    if not tracks and not vias:
        return None
    return {"tracks": len(tracks), "vias": len(vias),
            "nets": sorted({item.net for item in tracks + vias if item.net}, key=natural_key)}


def _is_own(name: str, uuid: str, area_id: str, known_uuid: Optional[str], prefix: str) -> bool:
    """Is the rule area `name` / `uuid` THE area `area_id`: the one named `pcbx:<id>`, or the one the area was made
    from (`known_uuid`: the `source.uuid` of an area that was picked from a rule area of another name)."""
    return name == prefix + area_id or bool(known_uuid and uuid == known_uuid)


def own_rule_area(board, area_id: str, uuid: Optional[str] = None, prefix: str = RULE_AREA_PREFIX) -> Optional[dict]:
    """What the board says of the rule area that is the area `area_id` -> {"name", "uuid", "flags": {tracks, vias,
    pads, copperpour, footprints: allowed | not_allowed}}; None where the board carries no such rule area (an area
    of the JSON file alone)."""
    for zone in board.zones:
        if zone.keepout is None or zone.footprint is not None:
            continue
        if _is_own(zone.name or "", zone.uuid, area_id, uuid, prefix):
            return {"name": zone.name, "uuid": zone.uuid, "flags": dict(zone.keepout)}
    return None


def allow_in_own_rule_area(board_path, area_id: str, uuid: Optional[str] = None, prefix: str = RULE_AREA_PREFIX) -> List[str]:
    """D-040 (see above): in the BOARD FILE `board_path` - the working copy of a run, never an input - the rule area
    that is the area `area_id` gets `allowed` for tracks, vias and pads. Every other byte of the file stays.
    -> the words that were changed ([] where the board carries no such rule area or it forbids none of the three)."""
    from .. import sexpr
    document = sexpr.load(board_path)
    changed: List[str] = []
    for zone in document.root.children("zone"):
        keepout = zone.child("keepout")
        if keepout is None or not _is_own(zone.value("name") or "", zone.value("uuid") or "", area_id, uuid, prefix):
            continue
        for flag in OWN_FLAGS:
            node = keepout.child(flag)
            if node is not None and node.value() == "not_allowed":
                node.set_atoms("allowed")
                if flag not in changed:
                    changed.append(flag)
    if changed:
        sexpr.dump(document, board_path)
    return changed
