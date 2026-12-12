"""
pcbx.params.values - v1's own values, declared (task C-601; swarm/INTERFACES.md C.3).

What pcbx's rules engine (pcbx.rules, v1) calculates for a board - the width of every net on every layer, its
clearance, its via, the currents behind them, the temperature rise, the manufacturing minima - is read HERE as
records of the registry. The value is v1's, to the last digit (it is taken from what `pcbx.rules.derive` returns,
the content of rules.json); the record adds how it came about: the candidates with their inputs and sources, the
rule that chose among them, the floor it may never go below.

    context = params.Context.open(project)            # v1's engine, once: classes, currents, layer plan, rules
    params.resolve("route.track_width", context, net="+5V", layer="F.Cu")

    key                     scope        unit    what                                             the owner's word
    fab.track               -            mm      least track width pcbx designs to                `manufacturing:` (v1)
    fab.track_nominal       -            mm      width of a signal net nothing is known about     `manufacturing:`
    fab.clearance           -            mm      least clearance between two nets                 `manufacturing:`
    fab.via_diameter        -            mm      least via diameter                               `manufacturing:`
    fab.via_drill           -            mm      least via drill                                  `manufacturing:`
    fab.hole_to_hole        -            mm      least distance between two holes                 `manufacturing:`
    fab.hole_to_copper      -            mm      least distance hole to foreign copper            `manufacturing:`
    fab.copper_to_edge      -            mm      least distance copper to the board's edge        `manufacturing:`
    fab.via_in_pad          -            -       may a via stand in a pad (true, false, tabs)     `manufacturing:`
    rules.temperature_rise  -            K       the rise widths and via counts are sized for     `parameters:`
    rules.current           net          A       what the net carries                             `currents:` (v1)
    route.track_width       net, layer   mm      the width pcbx lays the net's trunk with         `parameters:`
    route.clearance         net          mm      clearance of the net to copper of other nets     `parameters:`
    route.via_diameter      net          mm      the net's via                                    `parameters:`
    route.via_drill         net          mm      its drill                                        `parameters:`
    route.via_count         net          count   vias a layer change of the trunk needs           `parameters:`
    route.via               net          -       {"diameter", "drill", "count"}: the three        (its three parts)
    route.via_single        net          -       ONE larger via for the net's whole current       (follows the via and the widths)
    route.stub_width        net, layer   mm      least width any conductor of the net may have    (follows the pads' currents)
    route.neck_width        net, pad     mm      width at a pad narrower than its current needs   (follows the pad)
    route.neck_length       net, pad     mm      how long that narrow piece may be                (follows the pad)
    route.layers            net          -       the copper layers the net may be laid on         `layer_plan:` (v1)
    route.via_budget        net          count   through vias the net may take                    (the knowledge base)
    route.pair_width        net          mm      width of the lines of the net's pair             the project's own rules
    route.pair_gap          net          mm      gap between them                                 the project's own rules
    route.pair_impedance    net          ohm     the differential impedance that gives            (follows the two)

THE OWNER'S WORD. v1 lets the owner fix a current (`currents:` of <stem>.pcbx.yaml or knowledge/boards/<stem>.yaml)
and the manufacturing minima of a board (`manufacturing:`); these stay where they are, and their records say
"owner". (C-605: `pcbx params --set rules.current@net=+5V 2.5` and `--set fab.track 0.15` write that ONE line of the
file beside the project. An owner's minimum may be above or below the profile's, never below the factory's own limit
of the profile - the FLOOR of every `fab.*` record that has one ('never set a rule below these', the knowledge base
on its factory_limits); the nominal track is never thinner than the least one. What FOLLOWS a net's current - its
width, its via count, its stubs, its necks - says whose current it is: 'IPC-2152: the owner's 3 A ...', '... - it
follows the owner's current of the net, 3 A'.) Everything else the owner may set under `parameters:` of the same file - `key: value`,
`"key@net=+5V": value` (the net on every layer) or `"key@net=+5V,layer=F.Cu": value`. An owner's value may be
ABOVE what was calculated, never below the record's floor: `params.Refused` says the reason, and no rule is weakened.

THE REST. The numbers of pcbx's knowledge base are records too - `pref.<path>` (knowledge/preferences.yaml: costs,
grids, distances, weights, the constants of the models), `recovery.<path>` (knowledge/recovery.yaml: its limits, the
order and cost of every step) and `hard.<rule>.<param>` (the limits of the hard rules) -, declared by
pcbx.params.known; and so are the named numbers of pcbx's own code - `code.<module>.<name>`, declared by
pcbx.params.constants from the source of the modules. `knowledge_base()` and `code_constants()` load the two modules
where their records are needed - `Context.open` (the knowledge base), `pcbx params` (both), a run whose owner names
one of their keys -, so a plain v1 run never reads them (`known_failure` / `constants_failure` say why where a module
could not be loaded). They hold for every board: an entry for one of them under `parameters:` is refused with that
sentence.

HONOURED BY THE RUN - the switch V2-PARAMS, two calls from v1's engine. A board whose owner says nothing here
never meets the switch (it is asked only where there is an owner's word), and with it off both calls change nothing:
    owner_inputs(project, currents)        from pcbx.rules.currents.estimate: the owner's temperature rise becomes
                                           `default_dt_k` of the run's currents (and so of currents.yaml)
    for_derive(project, classes, currents, profile, plan) -> Honoured | None
                                           from pcbx.rules.derive. `.minima(minimum)`: the design minima with the
                                           owner's `manufacturing:` of the board in them (v1 told them to the judge
                                           alone). `.nets(nets, rise)`: after every net has its values and BEFORE
                                           the net classes and custom rules are made of them, the owner's width,
                                           clearance and via of each net are written into `nets` and marked there -
                                           nets[net]["owner"] = {"route.track_width@layer=F.Cu,net=+5V": {"value",
                                           "calculated"}} - so rules.json says what was overridden, and a record
                                           made from such rules still knows what pcbx had calculated.
An owner's value below its floor, and an entry that names no parameter, net or layer of the board, end the run as an
input that cannot be used (exit code 2, the reason in one line): nothing is weakened and nothing is passed over.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from . import Context, ParamError, Refused, Value, _hold_kind, declare, resolve, scope_text

SWITCH = "V2-PARAMS"
GROUP_FAB, GROUP_CURRENT, GROUP_ROUTE = "Manufacturing", "Currents", "Tracks and vias"
EPS = 1e-9                                          # two numbers of rules.json are the same within this (it rounds to 1e-4)
OWN_GROUPS = ("fab.", "rules.", "route.")          # the keys of this module: what `Honoured.nets` answers for
DERIVED_FROM = ("track_mm", "clearance_mm", "via_diameter_mm", "via_drill_mm")      # the minima pcbx.rules.derive reads
# design_min of a manufacturing profile (knowledge/preferences.yaml) -> key, unit, what it is, the factory's own limit
FAB = (
    ("fab.track", "track_mm", "mm", "least track width pcbx designs to", "track_space_1oz_mm"),
    ("fab.track_nominal", "track_nominal_mm", "mm", "track width of a signal net nothing else is known about", None),
    ("fab.clearance", "clearance_mm", "mm", "least clearance between copper of two nets", "track_space_1oz_mm"),
    ("fab.via_diameter", "via_diameter_mm", "mm", "least via diameter", "via_diameter_mm"),
    ("fab.via_drill", "via_drill_mm", "mm", "least via drill", "via_drill_mm"),
    ("fab.hole_to_hole", "hole_to_hole_mm", "mm", "least distance between two holes, wall to wall", "hole_to_hole_mm"),
    ("fab.hole_to_copper", "hole_to_copper_mm", "mm", "least distance between a hole and copper of another net", None),
    ("fab.copper_to_edge", "copper_to_edge_mm", "mm", "least distance between copper and the board's edge",
     "copper_to_edge_routed_mm"),
    ("fab.via_in_pad", "via_in_pad", "", "may a via stand in a pad (true: filled and capped vias are ordered; tabs: in a "
                                         "tab of its own net)", None),
)
ORIGIN_OF_BASIS = {"datasheet": "project", "part": "standard", "connector": "standard", "sum of loads": "calculated",
                   "ASSUMED": "assumed"}


# --------------------------------------------------------------------------------------------- the rest
KNOWN_PREFIXES, CODE_PREFIXES = ("pref.", "recovery.", "hard."), ("code.",)        # the keys of the two modules below
known, known_failure = None, ""
constants, constants_failure = None, ""


def knowledge_base():
    """pcbx.params.known - the numbers of the knowledge base as records (pref.*, recovery.*, hard.*) -, loaded where
    they are needed (see the module text). -> the module, or None: `known_failure` then says why, `pcbx params
    --check` reports it, and nothing else fails on it."""
    global known, known_failure
    if known is None and not known_failure:
        try:
            from . import known as module
            known = module
        except Exception as error:
            known_failure = f"pcbx.params.known cannot be loaded: {type(error).__name__}: {error}"
    return known


def code_constants():
    """pcbx.params.constants - the named numbers of pcbx's own code as records (code.*) -, loaded where they are asked
    for: by `pcbx params`, and by a run whose owner names one of them. -> the module, or None (`constants_failure`)."""
    global constants, constants_failure
    if constants is None and not constants_failure:
        try:
            from . import constants as module
            constants = module
        except Exception as error:
            constants_failure = f"pcbx.params.constants cannot be loaded: {type(error).__name__}: {error}"
    return constants


# --------------------------------------------------------------------------------------------- what the context holds
def _rules(context: Context) -> dict:
    if not isinstance(context.rules, dict) or not isinstance(context.rules.get("nets"), dict):
        raise ParamError("this value is v1's: it needs the rules of the board (params.Context.open(project) makes them)")
    return context.rules


def _net(context: Context, net) -> dict:
    entry = _rules(context)["nets"].get(net)
    if entry is None:
        raise ParamError(f"the net {net!r} has no rules: pcbx derives them for a net with two or more pads")
    return entry


def _calculated(entry: dict, key: str, scope: dict, value):
    """What pcbx calculated for a value of a net: `value` as the rules hold it - or, where a run with the switch on
    has written the owner's value there (`honour`), what it noted as calculated."""
    marked = (entry.get("owner") or {}).get(f"{key}@{scope_text(scope)}")
    return marked["calculated"] if isinstance(marked, dict) and "calculated" in marked else value


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _said(number) -> str:
    return f"{number:g}" if _is_number(number) else str(number)


def _current_of(context: Context, net):
    """The record of the net's current, None where the net has none (or the context no currents)."""
    if not isinstance(context.currents, dict):
        return None
    try:
        return resolve("rules.current", context, net=net)
    except ParamError:
        return None


def _whose(current) -> str:
    """'the owner's ' where the current a value is sized for is the owner's word (`currents:` of his file), else ''."""
    return "the owner's " if current is not None and current.origin == "owner" else ""


def _follows(context: Context, net, entry: dict, trail: list) -> str:
    """C-605: a value that FOLLOWS the net's current says whose current that is - the trail gets the current with its
    origin, and where it is the owner's the reason ends with ' - it follows the owner's current of the net, 3 A'."""
    current = _current_of(context, net) if entry.get("amps") else None
    if current is None:
        return ""
    trail.append({"what": "the net's current, which the widths of the net are sized for", "value": current.value, "unit": "A",
                  "origin": current.origin, "source": "rules.current"})
    return f" - it follows the owner's current of the net, {_said(current.value)} A" if current.origin == "owner" else ""


# --------------------------------------------------------------------------------------------- manufacturing
def _profile(context: Context) -> Tuple[str, dict, dict, dict]:
    """(name, design_min, factory_limits, the owner's `manufacturing:` of this board) - as v1 chooses the profile:
    the owner's word for the board first, then the profile of the run."""
    from .. import knowledge
    manufacturing = knowledge.load().pref["manufacturing"]
    owner = context.user.get("manufacturing")
    owner = dict(owner) if isinstance(owner, dict) else {}
    name = str(owner.get("profile") or context.profile or manufacturing["default_profile"])
    if name not in manufacturing["profiles"]:
        raise ParamError(f"unknown manufacturing profile '{name}' (knowledge/preferences.yaml has: "
                         f"{', '.join(manufacturing['profiles'])})")
    profile = manufacturing["profiles"][name]
    return name, profile["design_min"], profile.get("factory_limits") or {}, owner


def _factory(limit, context: Context):
    """The factory's limit as one number: a limit that differs by the number of layers is taken for this board."""
    if isinstance(limit, dict):
        layers = len(getattr(context.board, "copper_layers", None) or ())
        if "two_layer" in limit and "multilayer" in limit and layers:
            return limit["two_layer"] if layers <= 2 else limit["multilayer"]
        numbers = [value for value in limit.values() if isinstance(value, (int, float)) and not isinstance(value, bool)]
        return max(numbers) if numbers else None
    return limit


def _fab(name: str, unit: str, what: str, factory_name: Optional[str]):
    def calculation(context: Context) -> Value:
        profile, design, factory, owner = _profile(context)
        if name not in design:
            raise ParamError(f"the manufacturing profile '{profile}' has no `{name}` (knowledge/preferences.yaml)")
        value = design[name]
        source = f"knowledge/preferences.yaml manufacturing.profiles.{profile}.design_min.{name}"
        trail = [{"what": f"the profile '{profile}': {what}", "value": value, "unit": unit, "source": source}]
        limit = _factory(factory.get(factory_name), context) if factory_name else None
        floor, lifted = None, None
        if limit is not None:
            limit_source = f"knowledge/preferences.yaml manufacturing.profiles.{profile}.factory_limits.{factory_name}"
            trail.append({"what": "the factory's own limit" + (" for 1 oz copper" if "1oz" in factory_name else "")
                                  + " (pcbx designs to the profile, never below this)", "value": limit,
                          "unit": unit, "source": limit_source})
            # C-605: 'never set a rule below these' (the knowledge base on its factory_limits) - the FLOOR of an owner's minimum
            floor = {"value": limit, "what": "the factory's own limit" + (" for 1 oz copper" if "1oz" in factory_name else ""),
                     "source": limit_source}
        elif name == "track_nominal_mm" and "track_mm" in design:
            least = resolve("fab.track", context)
            floor = {"value": least.value, "what": "the least track width pcbx designs to (fab.track)", "source": "fab.track"}
            if _is_number(value) and _is_number(least.value) and value < least.value - EPS:
                lifted = least                  # a least width stricter than the profile's nominal: the nominal follows it
        if name in owner and owner[name] != value:
            own = owner[name]
            where = f"{context.user_source or 'the user file'}: manufacturing.{name}"
            if name == "via_in_pad":                    # the owner's word has three values (N-029): true, false, tabs
                if not isinstance(own, bool) and own != "tabs":
                    raise ParamError(f"fab.via_in_pad: the owner's value {own!r} is none of true, false, tabs ({where})")
            else:
                _hold_kind("fab." + name[:-3] if name.endswith("_mm") else "fab." + name, own, value, unit, "the owner's value")
            return Value(own, "owner", f"the owner's value for this board ({where}); the profile '{profile}' "
                                       f"says {_said(value)} {unit}".rstrip(), trail=trail, calculated=value, floor=floor)
        if lifted is not None:
            # C-605 (the CHECKER's probe of 2026-12-07): an owner who makes the LEAST track width stricter than the
            # profile's nominal weakens nothing - the profile's own nominal is raised to it and says so. Only an
            # OWNER's nominal below the least width is refused (above: his two words would contradict each other).
            whose = "the owner's " if lifted.origin == "owner" else ""
            trail.append({"what": f"{whose}least track width pcbx designs to", "value": lifted.value, "unit": unit,
                          "origin": lifted.origin, "source": "fab.track"})
            return Value(lifted.value, "calculated",
                         f"the profile '{profile}' says {_said(value)} {unit} - raised to {whose}least track width, "
                         f"{_said(lifted.value)} {unit} (fab.track): no track of a signal net is thinner than the least one",
                         trail=trail, rule="the larger of the two", floor=floor)
        return Value(value, "fab", f"the profile '{profile}': {what}", trail=trail, floor=floor)
    return calculation


for _key, _name, _unit, _what, _factory_name in FAB:
    declare(_key, unit=_unit, group=GROUP_FAB, what=_what, calc=_fab(_name, _unit, _what, _factory_name),
            owner_in="`manufacturing:` of the user file (<stem>.pcbx.yaml)")


def minima(context: Context, minimum: Optional[dict] = None) -> dict:
    """The design minima of the run in the form of the profile's `design_min` ({"track_mm": ...}): `minimum` (else
    the profile's own) with every value this module declares read as its record - so the owner's `manufacturing:`
    of the board is in them."""
    found = dict(minimum if minimum is not None else _profile(context)[1])
    for key, name, _unit, _what, _factory_name in FAB:
        if name in found:
            found[name] = resolve(key, context).value
    return found


# --------------------------------------------------------------------------------------------- currents
def _temperature_rise(context: Context) -> Value:
    from ..rules import currents as currents_module, ipc2152
    default = float(currents_module.default_dt_k())
    source = "knowledge/preferences.yaml ipc2152.default_dT_k"
    trail = [{"what": "pcbx's default rise", "value": default, "unit": "K", "source": source}]
    given = None
    for holder, name in ((context.rules, "dt_k"), (context.currents, "default_dt_k")):
        if isinstance(holder, dict) and holder.get(name):
            given = float(holder[name])
            break
    has_own, own = context.owner_value("rules.temperature_rise", {})
    if given is not None and abs(given - default) > EPS and not (has_own and _same(own, given)):
        trail.append({"what": "given to this run", "value": given, "unit": "K", "source": "the option --dt of `pcbx rules` / "
                                                                                          "`pcbx all`, or default_dt_k of the currents"})
        return Value(given, "project", f"{_said(given)} K was given to this run (--dt); pcbx's default is {_said(default)} K",
                     trail=trail, rule="what the run was given stands before the default")
    return Value(default, "assumed", f"{_said(default)} K: the rise every width and via count is sized for where the owner "
                                     f"says nothing else (IPC-2152's chart is read at it)", trail=trail,
                 floor={"value": ipc2152.DT_EFF_RANGE_K[0], "what": "the lower end of the IPC-2152 fit",
                        "source": "pcbx.rules.ipc2152 DT_EFF_RANGE_K"})


def _same(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) <= EPS
    except (TypeError, ValueError):
        return False


declare("rules.temperature_rise", unit="K", group=GROUP_CURRENT,
        what="temperature rise the track widths and via counts are sized for (IPC-2152)", calc=_temperature_rise)


def _current(context: Context, net) -> Value:
    currents = context.currents if isinstance(context.currents, dict) else None
    if currents is None:
        raise ParamError("the current of a net is v1's: the context has no currents (params.Context.open(project) makes them)")
    entry = (currents.get("nets") or {}).get(net)
    if entry is None:
        for skipped in currents.get("not_estimated") or []:
            if skipped.get("net") == net:
                raise ParamError(f"{net}: no current - {skipped.get('reason', 'pcbx could not estimate one')} "
                                 f"(say it in `currents:` of the user file)")
        raise ParamError(f"{net}: no current is listed - it is no supply, ground, high-current or switch-node net; "
                         f"its width does not come from a current")
    amps, basis, source = float(entry["amps"]), str(entry.get("basis") or ""), str(entry.get("source") or "")
    trail = [{"what": f"basis: {basis}", "value": amps, "unit": "A", "source": source or "pcbx.rules.currents"}]
    pads = entry.get("pads") or {}
    if pads:
        trail.append({"what": f"{len(pads)} pads of the net can source or sink less than this (currents.yaml `pads`)",
                      "value": min(float(value) for value in pads.values()), "unit": "A",
                      "source": "ACCEPTANCE_NOTES N-011: what a pad can carry"})
    if basis == "user":
        return Value(amps, "owner", f"the owner's value ({source or context.user_source or 'currents:'})", trail=trail)
    if basis not in ORIGIN_OF_BASIS:
        raise ParamError(f"{net}: the current has the basis {basis!r}, which pcbx.params.values does not know")
    return Value(amps, ORIGIN_OF_BASIS[basis], f"{basis}: {source}" if source else basis, trail=trail,
                 rule="the first basis that has a value: user, datasheet, part, connector, sum of loads, ASSUMED "
                      "(knowledge/preferences.yaml currents.basis_order)")


declare("rules.current", unit="A", scope=("net",), group=GROUP_CURRENT, what="the current the net carries (A rms)",
        calc=_current, owner_in="`currents:` of the user file (net: amps)")


# --------------------------------------------------------------------------------------------- tracks
def _track_width(context: Context, net, layer) -> Value:
    from ..rules import ipc2152
    entry = _net(context, net)
    if layer not in (entry.get("width_mm") or {}):
        raise ParamError(f"{net}: no width on {layer!r} (the copper layers of the board: {', '.join(entry.get('width_mm') or {})})")
    value = _calculated(entry, "route.track_width", {"net": net, "layer": layer}, entry["width_mm"][layer])
    least = entry["width_min_mm"][layer]
    project = entry.get("project") or {}
    own_least = float((project.get("track_width_min") or {}).get(layer) or 0.0)
    fab = resolve("fab.track", context)
    inputs = (entry.get("width_inputs") or {}).get(layer)
    trail = [{"what": "the project's own least width for the net on this layer (its rules in force)", "value": own_least,
              "unit": "mm", "source": "the project's custom rules, net classes and board minima (HR-TOOL-02)"},
             {"what": "the manufacturing minimum", "value": fab.value, "unit": "mm", "source": "fab.track"}]
    by_current, current = None, None
    if inputs:
        current = resolve("rules.current", context, net=net) if isinstance(context.currents, dict) else None
        by_current = inputs["ipc_width_mm"]
        named = {"current": {"value": inputs["current_a"], "unit": "A", "origin": current.origin if current else "project",
                             "source": "rules.current"},
                 "temperature rise": {"value": inputs["dt_k"], "unit": "K", "source": "rules.temperature_rise"},
                 "copper thickness of the layer": {"value": inputs["t_cu_um"], "unit": "um", "origin": "stackup",
                                                   "source": "the board's stackup"},
                 "board thickness": {"value": inputs["board_mm"], "unit": "mm", "origin": "stackup", "source": "the board's stackup"},
                 "nearest plane": {"value": inputs["plane_layer"], "origin": "stackup", "source": "pcbx.rules.planes"},
                 "distance to it": {"value": inputs["plane_dist_mm"], "unit": "mm", "origin": "stackup"},
                 "area of that plane": {"value": inputs["plane_area_in2"], "unit": "in2", "origin": "calculated"},
                 "reading of the chart": {"value": inputs["mode"], "origin": "standard",
                                          "source": "knowledge/preferences.yaml ipc2152.mode_default"},
                 "effective rise (the chart is read at it)": {"value": inputs["dt_eff_k"], "unit": "K", "origin": "calculated"},
                 "cross-section": {"value": inputs["area_mil2"], "unit": "mil2", "origin": "calculated"}}
        trail.append({"what": f"IPC-2152: the width that carries {_said(inputs['current_a'])} A at {_said(inputs['dt_k'])} K rise"
                              + (" (EXTRAPOLATED: outside the range of the fit)" if inputs.get("extrapolated") else ""),
                      "value": by_current, "unit": "mm",
                      "formula": f"{ipc2152.FORMULA_AREA}; {ipc2152.FORMULA_REVISED}; rounded up to 0.01 mm",
                      "inputs": named, "source": ipc2152.SOURCE})
        preferred = inputs["project_width_mm"]
    else:
        preferred = value if value > least + EPS else None
    if preferred is not None:
        trail.append({"what": "the width the project prefers for the net (its net class, or `opt` of a custom rule)",
                      "value": preferred, "unit": "mm",
                      "source": f"net class '{project.get('netclass')}'" if project.get("netclass") else "the project's rules"})
    floor = {"value": least, "what": "the least width of the net on this layer (the project's minimum, the manufacturing "
                                     "minimum and IPC-2152 for its current)", "source": "pcbx.rules: HR-TOOL-02, HR-MFG-01, HR-PWR-01"}
    rule = "the largest of the candidates; the IPC-2152 width rounded up to 0.01 mm"
    if value > least + EPS:
        return Value(value, "project", f"the project prefers {_said(value)} mm for the net"
                                       + (f" (net class '{project.get('netclass')}')" if project.get("netclass") else "")
                                       + f"; the least width is {_said(least)} mm", trail=trail, rule=rule, floor=floor)
    whose = _whose(current)                             # "the owner's " where the net's current is his word (C-605)
    its = f"the owner's current of {_said(inputs['current_a'])} A" if inputs and whose else "its current"
    if by_current is not None and least > max(own_least, float(fab.value)) + EPS:
        origin = "assumed" if inputs.get("extrapolated") else "calculated"
        return Value(value, origin, f"IPC-2152: {whose}{_said(inputs['current_a'])} A at {_said(inputs['dt_k'])} K rise on "
                                    f"{_said(inputs['t_cu_um'])} um copper needs {_said(by_current)} mm, rounded up to {_said(least)} mm"
                                    + (" - EXTRAPOLATED beyond the fit" if inputs.get("extrapolated") else ""),
                     trail=trail, rule=rule, floor=floor)
    if own_least >= float(fab.value) - EPS and own_least > 0:
        return Value(value, "project", f"the project's own minimum for the net on {layer}: {_said(own_least)} mm"
                                       + (f" (IPC-2152 asks {_said(by_current)} mm for {its}: less)" if by_current is not None else ""),
                     trail=trail, rule=rule, floor=floor)
    return Value(value, "fab", f"the manufacturing minimum, {_said(fab.value)} mm"
                               + (f" (IPC-2152 asks {_said(by_current)} mm for {its}: less)" if by_current is not None
                                  else ": no current is known for the net and the project asks for no more"),
                 trail=trail, rule=rule, floor=floor)


declare("route.track_width", unit="mm", scope=("net", "layer"), group=GROUP_ROUTE,
        what="width pcbx lays the net's trunk with on the layer", calc=_track_width)


def _clearance(context: Context, net) -> Value:
    from ..rules import spacing
    entry = _net(context, net)
    value = _calculated(entry, "route.clearance", {"net": net}, entry["clearance_mm"])
    own = float((entry.get("project") or {}).get("clearance") or 0.0)
    fab = resolve("fab.clearance", context)
    trail = [{"what": "the project's own clearance for the net (its rules in force)", "value": own, "unit": "mm",
              "source": "the project's custom rules, net classes and board minima (HR-TOOL-02)"},
             {"what": "the manufacturing minimum", "value": fab.value, "unit": "mm", "source": "fab.clearance"}]
    volts = (((context.classes or {}).get("nets") or {}).get(net) or {}).get("voltage_v") if isinstance(context.classes, dict) else None
    need = None
    if volts:
        need = max(spacing.spacing_mm(abs(volts), "outer_masked"), spacing.spacing_mm(abs(volts), "inner"))
        trail.append({"what": f"IPC-2221B spacing for {_said(abs(volts))} V (the larger of B4, outer with solder mask, and B1, inner)",
                      "value": need, "unit": "mm", "inputs": {"voltage": {"value": abs(volts), "unit": "V", "origin": "project",
                                                                         "source": "classes.json voltage_v"}},
                      "source": spacing.SOURCE})
    floor = {"value": value, "what": "the clearance pcbx derived (the project's own, the manufacturing minimum and "
                                     "IPC-2221B for the net's voltage): a rule is never loosened", "source": "pcbx.rules"}
    marked = f"route.clearance@{scope_text({'net': net})}" in (entry.get("owner") or {})
    said = "" if marked else str(entry.get("clearance_reason") or "")       # (v1's sentence; not the one an owner's value left)
    rule = "the largest of the candidates"
    if need is not None and need > max(own, float(fab.value)) + EPS:
        return Value(value, "standard", said or f"IPC-2221B for {_said(abs(volts))} V: {_said(need)} mm", trail=trail, rule=rule, floor=floor)
    if own > float(fab.value) + EPS:
        return Value(value, "project", said or f"the project's own clearance for the net: {_said(own)} mm", trail=trail, rule=rule, floor=floor)
    return Value(value, "fab", said or f"the manufacturing minimum, {_said(fab.value)} mm", trail=trail, rule=rule, floor=floor)


declare("route.clearance", unit="mm", scope=("net",), group=GROUP_ROUTE,
        what="clearance between copper of the net and copper of any other net", calc=_clearance)


# --------------------------------------------------------------------------------------------- vias
def _via_size(part: str, fab_key: str, said: str):
    def calculation(context: Context, net) -> Value:
        entry = _net(context, net)
        via = entry["via"]
        value = _calculated(entry, f"route.via_{part}", {"net": net}, via[part])
        smallest = (via.get("smallest") or {}).get(part, value)
        fab = resolve(fab_key, context)
        trail = [{"what": "the manufacturing minimum", "value": fab.value, "unit": "mm", "source": fab_key},
                 {"what": f"the smallest via {said} the project's minima and the manufacturing minimum allow for the net",
                  "value": smallest, "unit": "mm", "source": "the project's rules in force (HR-TOOL-02) and " + fab_key},
                 {"what": f"the via {said} of the net: the project's (its net class) where it asks for more than the minimum; "
                          f"a diameter never less than the drill and two annular rings",
                  "value": value, "unit": "mm", "source": "the project's net classes and board minima (HR-TOOL-02)"}]
        floor = {"value": smallest, "what": f"the smallest via {said} the project and the manufacturer allow for the net",
                 "source": "pcbx.rules: HR-MFG-01, HR-TOOL-02"}
        if value > float(fab.value) + EPS:
            return Value(value, "project", f"the project's via for the net: {said} {_said(value)} mm (the manufacturing "
                                           f"minimum is {_said(fab.value)} mm)", trail=trail, rule="the largest of the candidates", floor=floor)
        return Value(value, "fab", f"the manufacturing minimum, {_said(fab.value)} mm: the project asks for no larger via {said}",
                     trail=trail, rule="the largest of the candidates", floor=floor)
    return calculation


declare("route.via_diameter", unit="mm", scope=("net",), group=GROUP_ROUTE, what="diameter of the net's via",
        calc=_via_size("diameter", "fab.via_diameter", "diameter"))
declare("route.via_drill", unit="mm", scope=("net",), group=GROUP_ROUTE, what="drill of the net's via",
        calc=_via_size("drill", "fab.via_drill", "drill"))


def via_count(amps: Optional[float], drill_mm: float, dt_k: float) -> Tuple[int, Optional[float]]:
    """(vias a layer change needs for `amps`, what one via carries) - v1's own formula (pcbx.rules.derive)."""
    from ..rules import ipc2152
    if not amps:
        return 1, None
    return (ipc2152.via_count(amps, drill_mm, ipc2152.DEFAULT_PLATING_UM, dt_k),
            round(ipc2152.via_current_a(drill_mm, ipc2152.DEFAULT_PLATING_UM, dt_k), 3))


def _via_count(context: Context, net) -> Value:
    from ..rules import ipc2152
    entry = _net(context, net)
    via = entry["via"]
    value = _calculated(entry, "route.via_count", {"net": net}, via["count"])
    amps = entry.get("amps")
    floor = {"value": value, "what": "the vias the net's current needs at a layer change", "source": "pcbx.rules: HR-PWR-01 (IPC-2152 on the barrel)"}
    if not amps:
        return Value(value, "calculated", "one via at a layer change: no current is listed for the net that would ask for more",
                     trail=[{"what": "a layer change needs a via", "value": 1, "unit": "count", "source": "pcbx.rules.derive"}], floor=floor)
    drill = resolve("route.via_drill", context, net=net)
    rise = _rules(context).get("dt_k")
    per_via = via.get("amps_per_via")
    trail = [{"what": "IPC-2152 on the barrel: what one via carries", "value": per_via, "unit": "A", "formula": ipc2152.FORMULA_VIA,
              "inputs": {"drill": {"value": via["drill"], "unit": "mm", "origin": drill.origin, "source": "route.via_drill"},
                         "plating": {"value": ipc2152.DEFAULT_PLATING_UM, "unit": "um", "origin": "fab",
                                     "source": "knowledge/preferences.yaml ipc2152.via.plating_um"},
                         "temperature rise": {"value": rise, "unit": "K", "source": "rules.temperature_rise"}},
              "source": ipc2152.SOURCE},
             {"what": "the net's current", "value": amps, "unit": "A", "source": "rules.current"}]
    current = _current_of(context, net)
    if current is not None:
        trail[-1]["origin"] = current.origin
    return Value(value, "calculated", f"{_whose(current)}{_said(amps)} A over {_said(per_via)} A per via (drill {_said(via['drill'])} mm, "
                                      f"{_said(ipc2152.DEFAULT_PLATING_UM)} um plating, {_said(rise)} K rise): {value}",
                 trail=trail, rule="the current divided by what one via carries, rounded up; at least one", floor=floor)


declare("route.via_count", unit="count", scope=("net",), group=GROUP_ROUTE,
        what="vias a layer change of the net's trunk needs for its current", calc=_via_count)


def _via(context: Context, net) -> Value:
    parts = {name: resolve(f"route.via_{name}", context, net=net) for name in ("diameter", "drill", "count")}
    origins = [record.origin for record in parts.values()]
    origin = next(name for name in ("owner", "calculated", "project", "fab") if name in origins)      # the strongest word
    return Value({name: record.value for name, record in parts.items()}, origin,
                 "the net's via, of its three values: " + "; ".join(f"{name} {_said(record.value)} ({record.origin})"
                                                                    for name, record in parts.items()),
                 trail=[{"what": f"route.via_{name}", "value": record.value, "unit": record.unit, "source": record.reason}
                        for name, record in parts.items()],
                 calculated={name: record.calculated if record.origin == "owner" else record.value
                             for name, record in parts.items()} if origin == "owner" else None)


declare("route.via", scope=("net",), group=GROUP_ROUTE, what="the net's via: diameter and drill in mm, and how many a layer change needs",
        calc=_via, owner_in="its three parts under `parameters:`: route.via_diameter, route.via_drill, route.via_count")


def _via_single(context: Context, net) -> Value:
    """C-804 (v1's task B-326, switch V2-L728): the ONE via rules.json names for the net's whole current
    (pcbx.rules.vias) - the value the search lays at a layer change that would need a group of the class via. A net
    that keeps its count has no such value (ParamError, as for a net without a via budget)."""
    from ..rules import ipc2152, vias
    entry = _net(context, net)
    single = (entry.get("via") or {}).get("single")
    if not single:
        raise ParamError(f"{net}: no single via - the net keeps its class via and the count its current asks for (one is named "
                         f"only with the switch {vias.SWITCH}, where a via one drill step above the class via carries the net's "
                         f"whole current and is no wider than the net's narrowest track, and where the owner gives the net no "
                         f"via and no width of his own)")
    replaced, inputs = single.get("in_place_of") or {}, single.get("inputs") or {}
    amps, per_via, track = inputs.get("current_a"), single.get("amps_per_via"), single.get("track_mm")
    current = _current_of(context, net)
    trail = [{"what": "the class via of the net: a layer change of the net's current needs this many of them", "value": replaced.get("count"),
              "unit": "count",
              "inputs": {"diameter": {"value": replaced.get("diameter"), "unit": "mm", "source": "route.via_diameter"},
                         "drill": {"value": replaced.get("drill"), "unit": "mm", "source": "route.via_drill"},
                         "the net's current": {"value": amps, "unit": "A", "origin": current.origin if current is not None else "project",
                                               "source": "rules.current"}},
              "source": "route.via_count"},
             {"what": "IPC-2152 on the barrel: what ONE via of the next drill step carries", "value": per_via, "unit": "A",
              "formula": ipc2152.FORMULA_VIA,
              "inputs": {"drill": {"value": single["drill"], "unit": "mm", "origin": "assumed",
                                   "source": f"{_said(inputs.get('steps_above'))} step of {_said(inputs.get('drill_step_mm'))} mm above the "
                                             f"class drill (code.rules.vias.steps_above, code.rules.vias.drill_step_mm)"},
                         "plating": {"value": inputs.get("plating_um"), "unit": "um", "origin": "fab",
                                     "source": "knowledge/preferences.yaml ipc2152.via.plating_um"},
                         "temperature rise": {"value": inputs.get("dt_k"), "unit": "K", "source": "rules.temperature_rise"}},
              "source": ipc2152.SOURCE},
             {"what": "the net's narrowest track: the land of the single via is no wider (ASSUMED, pcbx.rules.vias)", "value": track,
              "unit": "mm", "source": "route.track_width, the smallest over the net's layers"}]
    return Value({"diameter": single["diameter"], "drill": single["drill"]}, "calculated",
                 f"ONE via of {_said(single['diameter'])} / {_said(single['drill'])} mm carries {_whose(current)}{_said(amps)} A "
                 f"({_said(per_via)} A by IPC-2152 on its barrel) in place of {_said(replaced.get('count'))} class vias of "
                 f"{_said(replaced.get('diameter'))} / {_said(replaced.get('drill'))} mm: the next drill step above the class drill, its "
                 f"land no wider than the net's narrowest track ({_said(track)} mm) - the search lays it at a layer change that "
                 f"would need the group (switch {vias.SWITCH})",
                 trail=trail, rule="the first drill step above the class drill, where one via of it carries the net's whole current "
                                   "and its land (the class via's ring kept) is no wider than the net's narrowest track; else none")


declare("route.via_single", scope=("net",), group=GROUP_ROUTE,
        what="ONE larger via that carries the net's whole current in place of a group of its class via: diameter and drill in mm "
             "(a net that keeps its count has no such value)",
        calc=_via_single, owner_in="route.via_diameter, route.via_drill, route.via_count and route.track_width under `parameters:`: "
                                   "an owner's via or width of the net takes the single via out")


# --------------------------------------------------------------------------------------------- stubs, necks, layers, budget
def _stub_width(context: Context, net, layer) -> Value:
    entry = _net(context, net)
    stubs = entry.get("stub_width_mm") or {}
    if layer not in stubs:
        raise ParamError(f"{net}: no stub width on {layer!r} (the copper layers of the board: {', '.join(stubs)})")
    value, least = stubs[layer], entry["width_min_mm"][layer]
    pads = entry.get("pad_amps") or {}
    trail = [{"what": "the least width of the net's trunk on this layer", "value": least, "unit": "mm",
              "source": "route.track_width (its floor)"}]
    rule = "the smaller of the trunk's least width and the width the least current of a pad needs"
    if entry.get("amps") and pads:
        smallest = min(float(amps) for amps in pads.values())
        trail.append({"what": f"IPC-2152 for the least current a pad of the net carries, {_said(smallest)} A - never below the "
                              f"project's and the manufacturing minimum", "value": value, "unit": "mm",
                      "inputs": {"least pad current": {"value": smallest, "unit": "A", "origin": "calculated",
                                                       "source": "currents.yaml `pads` (ACCEPTANCE_NOTES N-011)"}},
                      "source": "pcbx.rules.derive (IPC-2152, as for the trunk)"})
        if value < least - EPS:
            return Value(value, "calculated", f"a stub to a pad that carries {_said(smallest)} A may be {_said(value)} mm wide; the "
                                              f"trunk needs {_said(least)} mm (N-011: what a pad can source or sink)"
                                              + _follows(context, net, entry, trail), trail=trail, rule=rule)
    return Value(value, "calculated", f"as wide as the trunk's least width, {_said(least)} mm: no pad of the net is known to "
                                      f"carry less than the net" + _follows(context, net, entry, trail), trail=trail, rule=rule)


declare("route.stub_width", unit="mm", scope=("net", "layer"), group=GROUP_ROUTE,
        what="least width ANY conductor of the net may have on the layer: a stub to the pad with the least current",
        calc=_stub_width, owner_in="the currents of the net's pads (`currents:` of the user file) and route.track_width: "
                                   "it follows them")


def _neck(part: str):
    def calculation(context: Context, net, pad) -> Value:
        entry = _net(context, net)
        neck = (entry.get("neck") or {}).get(pad)
        if neck is None:
            raise ParamError(f"{net}: the pad {pad!r} needs no neck (it is as wide as the width its current needs, or the "
                             f"net carries no current)")
        width, length = neck["width_mm"], neck["length_mm"]
        if part == "length":
            return Value(length, "standard", f"a piece of track that serves one pad may be as narrow as the pad for {_said(length)} mm "
                                             f"(ACCEPTANCE_NOTES N-016 (5))",
                         trail=[{"what": "the length a neck at a pad may have", "value": length, "unit": "mm",
                                 "source": "ACCEPTANCE_NOTES N-016 (5); pcbx/rules/__init__.py NECK_LENGTH_MM"}])
        trail = [{"what": "the narrow side of the pad, never below the project's and the manufacturing minimum",
                  "value": width, "unit": "mm", "source": "the board (the pad's size) and pcbx.rules.derive"}]
        return Value(width, "calculated", f"the pad {pad} is narrower than the width its current needs: the track leaves it "
                                          f"{_said(width)} mm wide, for at most {_said(length)} mm (N-016 (5))"
                                          + _follows(context, net, entry, trail), trail=trail,
                     rule="the pad's narrow side where that is less than the width the pad's own current needs")
    return calculation


for _part, _what in (("width", "width of the track where it leaves a pad that is narrower than the width its current needs"),
                     ("length", "how long that narrow piece may be")):
    declare(f"route.neck_{_part}", unit="mm", scope=("net", "pad"), group=GROUP_ROUTE, what=_what, calc=_neck(_part),
            owner_in="pcbx's own values: they follow the size of the pad and the current it carries")


def _layers(context: Context, net) -> Value:
    entry = _net(context, net)
    allowed = [str(layer) for layer in entry.get("layers_allowed") or []]
    plan = context.layer_plan if isinstance(context.layer_plan, dict) else {}
    roles = {str(layer.get("name")): str(layer.get("role")) for layer in plan.get("layers") or [] if isinstance(layer, dict)}
    return Value(allowed, "calculated", f"a net of the class {entry.get('class')} may be laid on "
                                        f"{', '.join(allowed) or 'no layer'}: by the role the layer plan gives every layer",
                 trail=[{"what": "the role of every copper layer in the layer plan", "value": roles or allowed,
                         "source": "pcbx.layerplan (layer_plan.json; the owner's `layer_plan:` where there is one)"}],
                 rule="ground on every layer; a supply net on the signal and the supply-region layers; a fast net only where a "
                      "reference plane lies next to the layer (HR-SI-01); every other net on the signal layers "
                      "(pcbx.layerplan.layers_for)")


declare("route.layers", scope=("net",), group=GROUP_ROUTE, what="the copper layers the net may be laid on", calc=_layers,
        owner_in="`layer_plan:` of the user file (the role of each layer) and `classes:` (the net's class)")


def _via_budget(context: Context, net) -> Value:
    entry = _net(context, net)
    budget, net_class = entry.get("via_budget"), entry.get("class")
    if budget is None:
        raise ParamError(f"{net}: no via budget - nets of the class {net_class} have none")
    source = f"knowledge/preferences.yaml net_classes.{net_class}.via_budget"
    return Value(budget, "standard", f"a net of the class {net_class} may take {budget} through vias ({source})",
                 trail=[{"what": f"the via budget of the class {net_class}", "value": budget, "unit": "count", "source": source}])


declare("route.via_budget", unit="count", scope=("net",), group=GROUP_ROUTE,
        what="through vias the net may take (nets of a class without a budget have no such value)", calc=_via_budget,
        owner_in="pcbx's knowledge base (net_classes.<class>.via_budget) and the net's class (`classes:` of the user file)")


# --------------------------------------------------------------------------------------------- differential pairs
PAIR = (("route.pair_width", "width_mm", "mm", "track width of the two lines of the differential pair the net belongs to"),
        ("route.pair_gap", "gap_mm", "mm", "gap between the two lines of the differential pair the net belongs to"),
        ("route.pair_impedance", "z_diff_ohm", "ohm", "differential impedance the pair has with that width and gap"))


def _pair(context: Context, net) -> dict:
    for pair in _rules(context).get("pairs") or []:
        if isinstance(pair, dict) and net in (pair.get("p"), pair.get("n")):
            return pair
    raise ParamError(f"{net} is no line of a differential pair (pcbx.classify names the pairs of a board)")


def _pair_value(name: str, unit: str):
    def calculation(context: Context, net) -> Value:
        pair = _pair(context, net)
        value, basis = pair.get(name), str(pair.get("basis") or "")
        lines = f"{pair.get('p')} / {pair.get('n')}"
        if value is None:
            raise ParamError(f"{lines}: no value - {basis or 'the impedance of the pair could not be computed'}")
        target, layer, reference = pair.get("target_ohm"), pair.get("layer"), pair.get("reference")
        inputs = {"target": {"value": target, "unit": "ohm", "origin": "standard",
                             "source": f"the kind of the pair ({pair.get('kind')}): knowledge/preferences.yaml impedance.targets_ohm"},
                  "layer": {"value": layer, "origin": "calculated", "source": "the first outer layer the net may use (route.layers)"},
                  "reference plane": {"value": reference, "origin": "calculated", "source": "pcbx.layerplan"}}
        for key, said, part_unit in (("h_mm", "height over the plane (stripline: between the two planes)", "mm"),
                                     ("er", "relative permittivity of the dielectric", ""), ("t_mm", "copper thickness of the layer", "mm")):
            if pair.get(key) is not None:
                inputs[said] = {"value": pair[key], "unit": part_unit, "origin": "stackup", "source": "the board's stackup"}
        entry = {"what": f"{lines}: {basis}", "value": value, "unit": unit, "inputs": inputs,
                 "source": "IPC-2141A (pcbx.rules.impedance)" if pair.get("formula") else "pcbx.rules.derive"}
        if pair.get("formula"):
            entry["formula"] = str(pair["formula"])
        trail = [entry]
        other = pair.get("alternative")
        if isinstance(other, dict) and other.get(name) is not None:
            trail.append({"what": "what pcbx would take for the target (the project's own geometry is kept)", "value": other[name],
                          "unit": unit, "source": "IPC-2141A (pcbx.rules.impedance)"})
        reached = f" -> {_said(pair['z_diff_ohm'])} ohm on {layer} over {reference}" if pair.get("z_diff_ohm") is not None else ""
        reason = f"{lines} ({pair.get('kind')}, {_said(target)} ohm): {basis}{reached}"
        if basis.startswith("pair geometry of the project"):
            return Value(value, "project", reason, trail=trail, rule="the project's own pair geometry stands before the solved one")
        if pair.get("solved"):
            return Value(value, "calculated", reason, trail=trail,
                         rule="the width and the gap that reach the target impedance on the pair's layer, never below the "
                              "manufacturing minima")
        return Value(value, "assumed", reason, trail=trail, rule="without a reference plane or a stack-up no impedance can be "
                                                                  "computed: the net's own width and clearance stand")
    return calculation


for _key, _name, _unit, _what in PAIR:
    declare(_key, unit=_unit, scope=("net",), group=GROUP_ROUTE, what=_what, calc=_pair_value(_name, _unit),
            owner_in="the project's own rules - a net class with a pair width and gap, or a custom rule with diff_pair_gap: "
                     "pcbx keeps the project's pair geometry" if _key != "route.pair_impedance"
            else "route.pair_width and route.pair_gap: it follows from them")


# --------------------------------------------------------------------------------------------- the context of a project
def owner_values(project) -> Tuple[dict, str, dict, str]:
    """(the owner's `parameters:`, where they stand, the whole user file as v1 reads it, its file names). A project
    that is no project of a folder (a stand-in of a test) has no user file: nothing."""
    from .. import classify
    if getattr(project, "dir", None) is None or not getattr(project, "name", None):
        return {}, "the owner's values", {}, ""
    user, source = classify.user_file(project)
    parameters = user.get("parameters")
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ParamError(f"{source}: `parameters:` must be a mapping (`key: value`, `\"key@net=+5V\": value`)")
    return dict(parameters), (f"the owner's value in {source} (parameters:)" if parameters else "the owner's values"), user, source


def context_of(project, classes=None, currents=None, plan=None, rules=None, profile=None) -> Context:
    """The context of a run on `project` (a pcbx.project.Project, or its path). What is given is taken; what is missing
    v1's engine makes - classes (pcbx.classify), currents (pcbx.rules.currents), the layer plan, the rules
    (pcbx.rules.derive). The owner's values are read from the user file. Nothing is written."""
    from .. import classify, knowledge, layerplan, rules as rules_module
    from ..project import Project
    from ..rules import currents as currents_module
    if not isinstance(project, Project):
        project = Project.open(project)
    knowledge_base()                                    # pref.* recovery.* hard.* are read through this context too
    parameters, owner_source, user, source = owner_values(project)
    owner = user.get("manufacturing") if isinstance(user.get("manufacturing"), dict) else {}
    profile = str(profile or owner.get("profile") or knowledge.load().pref["manufacturing"]["default_profile"])
    if classes is None:
        classes = classify.classify_nets(project)
    if currents is None:
        currents = currents_module.estimate(project, classes)
    if plan is None:
        plan = layerplan.plan(project, classes)
    if rules is None:
        rules = rules_module.derive(project, classes, currents, profile, plan=plan)
    return Context(project=project, board=project.board(), rules=rules, classes=classes, layer_plan=plan, profile=profile,
                   owner=parameters, owner_source=owner_source, currents=currents, user=user, user_source=source)


def scopes(context: Context) -> Dict[str, List[dict]]:
    """Every scope the keys of this module have on the board of `context`: {key: [scope, ...]}, in a fixed order -
    what `pcbx params` lists (a net without a current has no `rules.current`)."""
    nets = sorted(_rules(context)["nets"])
    with_current = sorted(net for net in ((context.currents or {}).get("nets") or {}) if net in _rules(context)["nets"]) \
        if isinstance(context.currents, dict) else []
    found: Dict[str, List[dict]] = {key: [{}] for key, _name, _unit, _what, _factory_name in FAB}
    found["rules.temperature_rise"] = [{}]
    found["rules.current"] = [{"net": net} for net in with_current]
    found["route.track_width"] = [{"net": net, "layer": layer} for net in nets for layer in _rules(context)["nets"][net]["width_mm"]]
    for key in ("route.clearance", "route.via_diameter", "route.via_drill", "route.via_count", "route.via", "route.layers"):
        found[key] = [{"net": net} for net in nets]
    entries = _rules(context)["nets"]
    found["route.stub_width"] = [{"net": net, "layer": layer} for net in nets for layer in entries[net].get("stub_width_mm") or {}]
    necks = [{"net": net, "pad": pad} for net in nets for pad in sorted(entries[net].get("neck") or {})]
    found["route.neck_width"], found["route.neck_length"] = necks, [dict(scope) for scope in necks]
    found["route.via_budget"] = [{"net": net} for net in nets if entries[net].get("via_budget") is not None]
    found["route.via_single"] = [{"net": net} for net in nets if (entries[net].get("via") or {}).get("single")]     # (C-804, V2-L728)
    pairs = [pair for pair in _rules(context).get("pairs") or [] if isinstance(pair, dict) and pair.get("p") in entries]
    for key, name, _unit, _what in PAIR:                # a pair is listed once, under its P line
        found[key] = [{"net": pair["p"]} for pair in pairs if pair.get(name) is not None]
    return found


# --------------------------------------------------------------------------------------------- honoured by the run
def on() -> bool:
    """Is the switch V2-PARAMS on: do v1's stages take the owner's `parameters:`? (Asking it counts as met: this is
    asked only for a board whose owner has a word here.)"""
    from .. import improve
    return improve.on(SWITCH)


def _refused(source: str, error: Exception):
    """An owner's value pcbx cannot take ends the run as an input that cannot be used: one line, exit code 2."""
    from ..run import InputError
    return InputError(f"{source or 'the user file'}: {error}")


def _said_by_the_owner(project) -> Tuple[object, dict, str]:
    """(what stands under `parameters:` - as it is, not yet read -, the owner's `manufacturing:`, the file): what
    v1's stages look at BEFORE the switch is asked, so that a board whose owner says nothing never meets it."""
    from .. import classify
    if getattr(project, "dir", None) is None or not getattr(project, "name", None):
        return None, {}, ""
    user, source = classify.user_file(project)
    own = user.get("manufacturing")
    return user.get("parameters"), (dict(own) if isinstance(own, dict) else {}), source


def _owner_rise(project) -> Tuple[Optional[float], str]:
    """(the owner's temperature rise of `parameters:`, its file) - (None, file) without one or with the switch off."""
    written, _own, source = _said_by_the_owner(project)
    named = isinstance(written, dict) and any(
        str(name).strip().partition("@")[0].strip() == "rules.temperature_rise" for name in written)
    if not (named or (written and not isinstance(written, dict))) or not on():
        return None, source
    try:
        parameters, owner_source, user, source = owner_values(project)
        context = Context(project=project, owner=parameters, owner_source=owner_source, user=user, user_source=source)
        record = resolve("rules.temperature_rise", context)
    except ParamError as error:
        raise _refused(source, error) from error
    if isinstance(record.value, bool) or not isinstance(record.value, (int, float)):
        raise _refused(source, ParamError(f"rules.temperature_rise: {record.value!r} is no temperature rise in K"))
    return float(record.value), source


def owner_inputs(project, currents: dict) -> dict:
    """Called by pcbx.rules.currents.estimate with what it estimated: the owner's temperature rise (`parameters:`
    rules.temperature_rise) becomes `default_dt_k` of these currents, so every width, every via count and
    currents.yaml are of one rise. -> `currents` (changed in place). Without such a value, or with the switch off:
    as it came."""
    rise, _source = _owner_rise(project)
    if rise is not None:
        currents["default_dt_k"] = rise
    return currents


def given_rise(project, option: float) -> float:
    """Called by the stage of `pcbx rules` with its option --dt (which has a default: it is always there): the rise
    the run takes. Without an owner's rise, or with the switch off: the option, as in v1.0.0. With one: the owner's -
    unless the option names ANOTHER rise than pcbx's default, which is two rises for one run (exit code 2)."""
    rise, source = _owner_rise(project)
    if rise is None or _same(rise, option):
        return option
    if not _same(option, _default_rise()):
        raise _refused(source, ParamError(f"rules.temperature_rise: the owner's {_said(rise)} K, and --dt {_said(option)} K on the "
                                          f"command line: two rises for one run - take one of them out"))
    return rise


class Honoured:
    """The owner's values for ONE call of pcbx.rules.derive (see the module text). Made by `for_derive`."""

    def __init__(self, context: Context):
        self.context = context

    def minima(self, minimum: dict) -> dict:
        try:
            return minima(self.context, minimum)
        except ParamError as error:
            raise _refused(self.context.user_source, error) from error

    def nets(self, nets: Dict[str, dict], rise: float) -> List[str]:
        """Write the owner's width, clearance and via of each net into `nets`, marked. -> one line per value taken."""
        context, said = self.context, []
        if not context.owner:
            return said
        context.rules = {"nets": nets, "dt_k": rise, "profile": context.profile}
        try:
            record = resolve("rules.temperature_rise", context)
            if record.origin == "owner" and not _same(record.value, rise):
                raise ParamError(f"rules.temperature_rise: the owner's {_said(record.value)} K, and {_said(rise)} K given to this "
                                 f"run (--dt): two rises for one run - take one of them out")
            for net in sorted(nets):
                self._one(net, nets[net], rise, said)
        except ParamError as error:
            raise _refused(context.user_source, error) from error
        unmet = [name for name in context.owner_unmet() if name.startswith(OWN_GROUPS + KNOWN_PREFIXES + CODE_PREFIXES)]
        if any(name.startswith(KNOWN_PREFIXES) for name in unmet):       # what is no value of one board at all: its module
            knowledge_base()                                             # is loaded to say where such a value belongs
        if any(name.startswith(CODE_PREFIXES) for name in unmet):
            code_constants()
        if unmet:
            raise _refused(context.user_source, ParamError(
                "`parameters:` names no parameter, net or layer of this board: " + ", ".join(_where(name) for name in unmet)))
        return said

    def _one(self, net: str, entry: dict, rise: float, said: List[str]) -> None:
        from .. import rules as rules_module
        context = self.context
        for layer in list(entry["width_mm"]):
            record = resolve("route.track_width", context, net=net, layer=layer)
            if record.origin == "owner":
                entry["width_mm"][layer] = _mark(entry, record, said)
        record = resolve("route.clearance", context, net=net)
        if record.origin == "owner":
            entry["clearance_mm"] = _mark(entry, record, said)
            entry["clearance_reason"] = (f"{entry.get('clearance_reason', '')}; the owner's value {_said(record.value)} mm "
                                         f"stands for it ({context.user_source or 'parameters:'})").lstrip("; ")
        via, own = entry["via"], {}
        for part in ("diameter", "drill"):
            record = resolve(f"route.via_{part}", context, net=net)
            own[part] = record.origin == "owner"
            if own[part]:
                via[part] = _mark(entry, record, said)
        if own["diameter"] or own["drill"]:
            ring = float(context.project.rules().board.get("min_via_annular_width") or 0.0)
            need = rules_module._ceil(via["drill"] + (ring + ring))          # v1's own line: the drill and two annular rings
            if via["diameter"] < need - EPS:
                if own["diameter"]:
                    raise Refused(f"{net}: a via with a drill of {_said(via['drill'])} mm needs a diameter of {_said(need)} mm "
                                  f"(two annular rings of {_said(ring)} mm, the project's minimum), not {_said(via['diameter'])} mm")
                said.append(f"{net}: the via's diameter follows the owner's drill: {_said(via['diameter'])} -> {_said(need)} mm "
                            f"(two annular rings of {_said(ring)} mm)")
                via["diameter"] = need
        if own["drill"] and entry.get("amps"):
            via["count"], via["amps_per_via"] = via_count(entry["amps"], via["drill"], rise)
        record = resolve("route.via_count", context, net=net)            # its floor: what the current needs with THIS drill
        if record.origin == "owner":
            if isinstance(record.value, bool) or not isinstance(record.value, int):
                raise ParamError(f"route.via_count: {record.value!r} is no number of vias ({net})")
            via["count"] = _mark(entry, record, said)
        # C-804 (v1's B-326, V2-L728): the single via pcbx names for a net's whole current stands in place of a group of
        # the CALCULATED class via beside tracks of the CALCULATED widths. Where the owner gives the net a via or a width
        # of his own, what he says is laid as it is - no single via in its place
        if via.get("single") and any(name.startswith(("route.track_width@", "route.via_")) for name in entry.get("owner") or {}):
            del via["single"]
            said.append(f"{net}: the owner's via or width of the net stands - no single via is named in the place of a group "
                        f"(route.via_single)")


def _deviates(own: dict, profile: str) -> bool:
    """Does the owner's `manufacturing:` name one of derive's four minima other than its profile has it?"""
    if not any(name in own for name in DERIVED_FROM):
        return False
    from .. import knowledge
    profiles = knowledge.load().pref["manufacturing"]["profiles"]
    design = (profiles.get(str(own.get("profile") or profile)) or {}).get("design_min") or {}
    return any(name in own and own[name] != design.get(name) for name in DERIVED_FROM)


def for_derive(project, classes: dict, currents: dict, profile: str, plan: Optional[dict]) -> Optional[Honoured]:
    """Called by pcbx.rules.derive before it calculates: the owner's values for this call - or None where the owner
    says nothing that derive reads (no `parameters:`, and `manufacturing:` names none of its four minima other than
    the profile has it), or the switch is off: then derive is v1.0.0's, and without an owner's word the switch is not
    even asked."""
    written, own, source = _said_by_the_owner(project)
    if not written and not _deviates(own, profile):
        return None
    if not on():
        return None
    try:
        parameters, owner_source, user, source = owner_values(project)
        return Honoured(Context(project=project, board=project.board(), classes=classes, layer_plan=plan, profile=profile,
                                owner=parameters, owner_source=owner_source, currents=currents, user=user, user_source=source))
    except ParamError as error:
        raise _refused(source, error) from error


def _where(name: str) -> str:
    """An owner's entry nothing met, with the place its value belongs to where that is not `parameters:`."""
    from . import declared
    key = name.partition("@")[0]
    for declaration in declared():
        if declaration.key == key and declaration.owner_in:
            return f"{name} (the owner's value of {key} is given as {declaration.owner_in})"
    return name


def _default_rise() -> float:
    from ..rules import currents as currents_module
    return float(currents_module.default_dt_k())


def _mark(entry: dict, record, said: List[str]):
    """Note in the net's entry that the owner's value stands for what was calculated; -> the value."""
    name = f"{record.key}@{scope_text(record.scope)}"
    entry.setdefault("owner", {})[name] = {"value": record.value, "calculated": record.calculated}
    said.append(f"{name}: the owner's value {_said(record.value)} {record.unit} stands for the calculated "
                f"{_said(record.calculated)} {record.unit}")
    return record.value
