"""
pcbx.fanout - the inward fan-out of pcbx v2 (F3; knowledge/research/fanout.md, swarm/DECISIONS.md D-018;
swarm/INTERFACES.md B.1; switch V2-FANOUT-INWARD for everything that lays copper).

    row = pcbx.fanout.decide(pads, via=..., clearance=..., stub=..., web=..., in_pad=...)     F3-1: the decision per package
    rows = pcbx.fanout.table(board, rules, classes=..., design=...)                           ... for every IC of a board
    shape = pcbx.fanout.describe(pads)                                                        the package as its pads show it
    places = pcbx.fanout.sites(pads, row)                                                     the via pattern of a row
    result = pcbx.fanout.fan_out(board, ref, rules, design, classes=..., scope="supply")      F3-2: pin, stub, via
    result = pcbx.fanout.fan_out_board(board, rules, design, classes=...)                     ... for every IC of a board

The decision is a calculation on the footprint's own pads (decide.py): it reads no board state and lays nothing, so
it needs no switch. The fan-out itself (inward.py: a ladder of via sites per pin, each tested exactly by v1's own
check; one site per pin, the pins of a side in their order) stands behind the switch V2-FANOUT-INWARD.

Every number this package uses is declared in `pcbx.fanout.values` through the parameter registry (pcbx.params).

NOTE ON ONE NAME. `pcbx.fanout.decide` is the FUNCTION: it hides the module decide.py for `from pcbx.fanout import
decide` and for `import pcbx.fanout.decide as x`. A name of that module is therefore imported from the module itself
- `from pcbx.fanout.decide import table` - never through the package.
"""
from .decide import PACKAGES, VERDICTS, allows_in_pad, decide, describe, inputs_for, pads_of, sites, table  # noqa: F401

_INWARD = ("fan_out", "fan_out_board", "judge", "to_board", "FanoutError", "SwitchOff")


def __getattr__(name: str):
    """The fan-out itself is loaded when it is asked for: it brings v1's router with it (numba), which the decision
    does not need."""
    if name in _INWARD:
        from . import inward
        return getattr(inward, name)
    raise AttributeError(f"module 'pcbx.fanout' has no attribute {name!r}")
