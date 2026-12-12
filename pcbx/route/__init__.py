"""
pcbx.route - the router of pcbx (BUILDER-A; swarm/INTERFACES.md sections 3 and 7).

    pcbx.route.grid      Grid, rasterise(polygon, grid), Fields(board, rules, exact), ViaField      obstacle fields
    pcbx.route.search    find_path(passable, via_ok, sources, targets, ...), polyline(path)         multi-layer A*
    pcbx.route.exact     Exact(board, rules, regions).check(candidates)                             the exact check (BUILDER-B)
    pcbx.route.core      Router(board, rules, rules_json, plan), Transaction, rip(board, start)     one connection at a time
    pcbx.route.connectivity                                                                         what is joined (BUILDER-B)
    pcbx.route.backends                                                                             routers for the general nets

    pcbx.route.route(project_copy, classes, rules, options) -> RunResult        task B-305
    pcbx.route.run.command(run)                                                 the stage behind `python -m pcbx route`

The modules are imported where they are used: `import pcbx.route` loads nothing heavy (the search is compiled by
numba on its first import and cached).
"""


def route(project_copy, classes=None, rules=None, options=None):
    """pcbx.route.route(project_copy, classes, rules, options) -> RunResult (INTERFACES 3): see pcbx.route.run.route."""
    from .run import route as run_route
    return run_route(project_copy, classes, rules, options)
