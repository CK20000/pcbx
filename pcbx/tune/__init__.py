"""
pcbx.tune - length tuning of pcbx v2 (F4; knowledge/research/length_tuning.md, swarm/DECISIONS.md D-020;
swarm/INTERFACES.md B.3; switch V2-LENGTH-TUNE for everything that lays copper or writes rules).

    found = pcbx.tune.length(board, net)                 F4-3: the length of a net as KiCad 9's DRC counts it
    table = pcbx.tune.lengths(board, nets=None)          ... of many nets at once
    mm = pcbx.tune.length_of_points(points)              ... and of a run of straight pieces: the same count
    groups = pcbx.tune.groups(project, classes, rules)   F4-1: the high-speed groups, each tolerance by calculation
    left = pcbx.tune.unnamed_pairs(project, classes)     ... and what looks like a pair but has no interface: no group
    done = pcbx.tune.write_rules(project_copy, groups)   ... and the length and skew rules in the copy's .kicad_dru
    result = pcbx.tune.tune(board, groups, rules, design)   F4-2: the shorter nets of a group lengthened by meanders

Measuring a length changes nothing and needs no switch (length.py); finding the groups neither (groups.py). Writing
the rules and laying the meanders (meander.py) stand behind the switch. KiCad's own verdict: pcbx.tune.judge.

NOTE ON TWO NAMES. `pcbx.tune.length` and `pcbx.tune.groups` are the FUNCTIONS: they hide the modules length.py and
groups.py for `from pcbx.tune import length` and for `import pcbx.tune.length as x`. A name of one of these modules
is therefore imported from the module itself - `from pcbx.tune.length import lengths`, `from pcbx.tune.groups import
BEGIN` - never through the package.
"""
from .length import height_counts, layer_ids, length, length_of_points, lengths, via_height  # noqa: F401
from .groups import SwitchOff, TuneError, groups, rules_text, unnamed_pairs, write_rules  # noqa: F401
from .meander import tune  # noqa: F401
