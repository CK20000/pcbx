"""
B-330 (switch V2-POUR-REJOIN) - the mend of the route stage joins a parted pour by VIAS before a track is asked for:
pcbx.route.run._parted_pours and _rejoin_pours (pcbx.power.stitch.rejoin itself is tested with KiCad in
test_power_stitch.py).

  * WHICH NETS: a net of the mend's list that HAS A ZONE on the board and has MORE open connections on KiCad's fill
    than before any copper was laid - and that was not asked before in this run (state["rejoin_asked"]: ONE call a
    net); the switch is asked only where such a net is, and with the switch off the answer is [] (the mend is what it
    was);
  * THE CALL: `rejoin` on the mend's router with the nets, out of the mend's time; every net is said in the log - how
    many pieces, how many joined, the vias the count asked, how many joins were taken back because their count found
    no place, what is left and why; a helper that fails is said, costs the mend nothing and the nets are not asked
    again.

No KiCad is needed.
"""
import unittest
from unittest import mock

from pcbx.route import run as route_run


def zone(net: str):
    made = mock.Mock()
    made.net = net
    return made


class WhichNets(unittest.TestCase):
    def setUp(self):
        self.filled = mock.Mock()
        self.filled.copper_zones = [zone("GND"), zone("3V3"), zone("")]
        self.now = {"GND": 8, "3V3": 2, "SIG": 3, "5V": 4}
        self.before = {"GND": 5, "3V3": 2, "SIG": 1, "5V": 1}

    def test_a_net_with_a_zone_and_more_open_than_before_the_run(self):
        with mock.patch("pcbx.power.stitch.rejoin_on", return_value=True) as asked:
            self.assertEqual(route_run._parted_pours(self.filled, ["3V3", "5V", "GND", "SIG"], self.now, self.before, {}), ["GND"])
            asked.assert_called_once_with()
            # (3V3: a zone, as open as before; SIG and 5V: more open, no zone)
            self.assertEqual(route_run._parted_pours(self.filled, ["GND"], self.now, self.before, {"rejoin_asked": {"GND"}}), [])
            self.assertEqual(asked.call_count, 1)                           # asked once in this run: the switch is not asked

    def test_the_switch_is_asked_only_where_such_a_net_is_and_off_is_nothing(self):
        with mock.patch("pcbx.power.stitch.rejoin_on", return_value=False) as asked:
            self.assertEqual(route_run._parted_pours(self.filled, ["3V3", "SIG"], self.now, self.before, {}), [])
            asked.assert_not_called()
            self.assertEqual(route_run._parted_pours(self.filled, ["GND"], self.now, self.before, {}), [])
            asked.assert_called_once_with()


class TheCall(unittest.TestCase):
    def setUp(self):
        self.run = mock.Mock()
        self.mender = mock.Mock()
        clock = mock.Mock()
        clock.left_for_mending.return_value = 90.0
        self.state = {"clock": clock}

    def said(self) -> str:
        return " | ".join(str(call.args[0]) for call in self.run.log.call_args_list)

    def test_every_net_is_said_and_one_that_got_no_via_is_not_asked_again(self):
        done = {"rows": [{"net": "GND", "pads": ["C1.2"], "layers": ["F.Cu"], "area_mm2": 12.5, "at": [10.5, 20.0], "said": ""},
                         {"net": "GND", "pads": ["C2.2", "C3.2"], "layers": ["F.Cu"], "area_mm2": 3.0, "at": None,
                          "said": "no place in the piece's own fill passes the exact check (14 asked)"},
                         {"net": "GND", "pads": ["C4.2"], "layers": ["F.Cu"], "area_mm2": 2.0, "at": None, "taken_back": True,
                          "said": "joined by a via at (30, 40) and taken back with 1 via(s) of its count: the layer change it makes "
                                  "needs 9 via(s) for 12 A and 7 of them found no place in the piece's own fill - the judge would "
                                  "read that (HR-PWR-01 (c))"},
                         {"net": "3V3", "pads": [], "layers": ["B.Cu"], "area_mm2": 1.0, "at": None,
                          "said": "no fill of the net lies over this piece on another layer with room for a via's land: a via "
                                  "cannot join it"}],
                "uuids": {"u1", "u2", "u3"}, "added": 1, "joined": {"GND": 1},
                "stitched": {"rows": [{"net": "GND", "added": [[11.0, 21.0], [12.0, 22.0]]}], "uuids": {"u2", "u3"}, "added": 2},
                "seconds": 0.4}
        with mock.patch("pcbx.power.stitch.rejoin", return_value=done) as rejoin, \
                mock.patch.object(route_run.time, "perf_counter", return_value=1000.0):
            self.assertIs(route_run._rejoin_pours(self.run, self.mender, ["3V3", "GND"], self.state), done)
            rejoin.assert_called_once_with(self.mender, ["3V3", "GND"], deadline=1090.0)     # out of the mend's own time
            self.assertEqual(self.state["rejoin_asked"], {"3V3", "GND"})                 # ONE call a net in a run
        said = self.said()
        self.assertIn("mend GND: 3 piece(s) of its pour had no way to the rest of the net - 1 joined again by a via in the piece's "
                      "own fill at (10.5, 20); 2 via(s) more for the count of those layer changes; 1 joined and taken back: the "
                      "count of the layer change found no place; left: the piece of C2.2, C3.2 - no "
                      "place in the piece's own fill passes the exact check (14 asked); the piece of C4.2 - joined by a via at "
                      "(30, 40) and taken back", said)
        self.assertIn("mend 3V3: 1 piece(s) of its pour had no way to the rest of the net - 0 joined again by a via in the piece's "
                      "own fill; left: the piece of no pad - no fill of the net lies over this piece", said)

    def test_no_time_limit_is_no_deadline(self):
        self.state["clock"].left_for_mending.return_value = 1e9
        nothing = {"rows": [], "uuids": set(), "added": 0, "joined": {}, "stitched": None, "seconds": 0.0}
        with mock.patch("pcbx.power.stitch.rejoin", return_value=nothing) as rejoin:
            route_run._rejoin_pours(self.run, self.mender, ["GND"], self.state)
        rejoin.assert_called_once_with(self.mender, ["GND"], deadline=None)
        self.assertEqual(self.state["rejoin_asked"], {"GND"})

    def test_a_helper_that_fails_is_said_and_costs_the_mend_nothing(self):
        with mock.patch("pcbx.power.stitch.rejoin", side_effect=RuntimeError("no fill is saved")), \
                mock.patch.object(route_run.ripup_module, "refresh") as refresh:
            done = route_run._rejoin_pours(self.run, self.mender, ["GND", "3V3"], self.state)
        self.assertEqual((done["rows"], done["added"], done["joined"], done["stitched"]), ([], 0, {}, None))
        refresh.assert_called_once_with(self.mender)
        self.assertEqual(self.state["rejoin_asked"], {"GND", "3V3"})
        self.assertIn("could not be joined by vias (RuntimeError: no fill is saved; V2-POUR-REJOIN)", self.said())


if __name__ == "__main__":
    unittest.main()
