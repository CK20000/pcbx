"""
X-906 (the coordinator, 2026-12-10) - A COPIED DESIGN TRAVELS WITH ITS LICENCE.

The registry's boards (boards/<name>) and the benchmark's inputs made from them (bench/boards/<name>) hold designs of
other people beside the owner's own. A design of somebody else carries IN ITS FOLDER the licence text as it stands at
its source and a SOURCE.json that says where it was read: the project, its author, the link at the commit or the tag,
the licence in words, the licence file or files, and what pcbx changed (a benchmark input has its routing taken off -
a share-alike licence asks that this is said). Held here against the FILES, not against words:

  * every folder of boards/ and of bench/boards/ stands in ONE of two states - it holds a SOURCE.json and a licence
    file, or it is named in NOT_CLEARED: the owner's own designs and his synthetic fixtures, for which no licence is
    stated anywhere in the tree. It is his to give (his word is asked; nobody writes one for him), and such a folder
    cannot travel to another repository as it is - the sync list of X-902 reads these lists. They may only SHRINK;
  * the licence files a SOURCE.json names lie beside it and are no empty files; where it gives a sha256 for its licence
    file (KiCad's demo projects: the text at the tag, read through GitLab's API) the file has that hash;
  * the board files a SOURCE.json lists as `the_same_as_the_tag` are the tree's files byte for byte: the copy IS the
    source's file, by its hash;
  * the one design under a NON-COMMERCIAL licence says so where a reader looks first: in its SOURCE.json's words.

What was read where: work/COORDINATOR/x906/FOUND.md (KiCad's own tree at the tags 9.0.6 and 8.0.9), the SOURCE.json of
each folder of boards/ for the downloaded designs (K-520 of v1, K-005 of v2). Not held here: that a licence's words are
understood rightly - a checker reads each again at its source.
"""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LICENCE_FILE = re.compile(r"^(LICEN[CS]E|COPYING)", re.IGNORECASE)


def folders(top: str) -> dict:
    return {path.name: path for path in sorted((ROOT / top).iterdir()) if path.is_dir()}


def licences_in(folder: Path) -> list:
    return sorted(path.name for path in folder.iterdir() if path.is_file() and LICENCE_FILE.match(path.name))


def named_licences(said: dict) -> list:
    """The licence files a SOURCE.json names for its own folder: `licence.file` (one) or `licence.files` (several)."""
    licence = said.get("licence") if isinstance(said.get("licence"), dict) else {}
    one, several = licence.get("file"), licence.get("files")
    return ([one] if isinstance(one, str) else []) + ([name for name in several if isinstance(name, str)]
                                                      if isinstance(several, list) else [])


class EveryCopiedDesignTravelsWithItsLicence(unittest.TestCase):
    # no licence is stated for these anywhere in the tree: the owner's own designs and the synthetic fixtures of his
    # earlier project (boards/SOURCES.md). His word is asked. The lists may only shrink.
    NOT_CLEARED = {
        "boards": ["automation", "esc_rev1", "esc_revB", "foc_g431", "h743_fc", "h743_fc_checkpoints", "pw_foc_drive",
                   "pw_test1", "pw_test2", "sensor_board", "synth_g4_6layer", "synth_led_2layer", "synth_led_6layer",
                   "synth_unknown_parts"],
        "bench/boards": ["automation", "esc_rev1", "foc_g431", "h743_fc", "pw_foc_drive", "pw_test1", "pw_test2",
                         "sensor_board", "synth_g4_6layer", "synth_led_2layer", "synth_led_6layer", "synth_unknown_parts"],
    }
    # KiCad's own demo projects: (KiCad's folder, the tag the copy is byte for byte, the licence that stands there)
    KICAD_DEMOS = {
        "complex_hierarchy": ("demos/complex_hierarchy", "9.0.6", "CC BY-SA 4.0"),
        "ecc83_tube_amp": ("demos/ecc83", "8.0.9", "CC BY-SA 4.0"),
        "multichannel_mixer": ("demos/multichannel", "9.0.6", "CC BY-SA 4.0"),
        "pic_programmer": ("demos/pic_programmer", "8.0.9", "CC BY-SA 4.0"),
        "royalblue54l_feather": ("demos/royalblue54L_feather", "9.0.6", "CERN-OHL-P v2"),
        "stickhub": ("demos/stickhub", "9.0.6", "CC BY-NC-SA 4.0"),
        "tinytapeout_rp2040": ("demos/tiny_tapeout", "9.0.6", "Apache"),
        "video_4layer": ("demos/video", "9.0.6", "CC BY-SA 4.0"),
    }

    def test_a_folder_has_its_licence_or_stands_in_the_list_of_what_is_not_cleared(self):
        for top, listed in self.NOT_CLEARED.items():
            found = folders(top)
            without = sorted(name for name, folder in found.items() if not licences_in(folder))
            self.assertEqual(without, sorted(listed), f"{top}: the folders without a licence file are exactly the listed ones")
            for name, folder in found.items():
                if name in listed:
                    continue
                self.assertTrue((folder / "SOURCE.json").is_file(), f"{top}/{name} holds a licence file and no SOURCE.json")
        # the benchmark's inputs are made from the registry's boards: what is not cleared there is not cleared here
        self.assertLessEqual(set(self.NOT_CLEARED["bench/boards"]), set(self.NOT_CLEARED["boards"]))

    def test_the_licence_files_a_source_names_lie_beside_it(self):
        seen = 0
        for top in self.NOT_CLEARED:
            for name, folder in folders(top).items():
                if not (folder / "SOURCE.json").is_file():
                    continue
                said = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
                named = named_licences(said)
                for file_name in named:
                    path = folder / file_name
                    self.assertTrue(path.is_file(), f"{top}/{name}: SOURCE.json names {file_name}, which is not there")
                    self.assertGreater(path.stat().st_size, 200, f"{top}/{name}/{file_name} is no licence text")
                    seen += 1
                licence = said.get("licence") if isinstance(said.get("licence"), dict) else {}
                hashes = licence.get("sha256")              # one file: its hash; several: {file: hash}
                for file_name, digest in ({licence.get("file"): hashes} if isinstance(hashes, str) else hashes or {}).items():
                    self.assertEqual(hashlib.sha256((folder / file_name).read_bytes()).hexdigest(), digest,
                                     f"{top}/{name}/{file_name} is not the text that was read at the source")
                if top == "bench/boards":                     # a benchmark input SAYS what was changed (share-alike asks it)
                    self.assertTrue(named, f"{top}/{name}: SOURCE.json names no licence file")
                    changed = said.get("changed")
                    self.assertTrue(changed and (isinstance(changed, str) or {"route", "place"} <= set(changed)),
                                    f"{top}/{name}: SOURCE.json does not say what pcbx changed for the route and the place input")
        self.assertGreaterEqual(seen, 27 + 8)                # (2026-12-10: 27 benchmark copies, KiCad's eight demos in boards/)

    def test_kicads_demos_are_the_files_of_the_tag_and_say_their_licence(self):
        for name, (kicad_folder, tag, licence) in self.KICAD_DEMOS.items():
            folder = ROOT / "boards" / name
            said = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8"))
            self.assertEqual(said["origin"]["tag"], tag, name)
            self.assertIn(kicad_folder, said["origin"]["project"] + " " + said["origin"]["link"], name)
            self.assertIn(licence, said["licence"]["licence"], name)
            self.assertEqual(hashlib.sha256((folder / said["licence"]["file"]).read_bytes()).hexdigest(),
                             said["licence"]["sha256"], name)
            same = {file_name: entry for file_name, entry in said["files"].items() if entry.get("the_same_as_the_tag")}
            self.assertTrue(same, f"{name}: no file is said to be the tag's")
            for file_name, entry in same.items():
                self.assertEqual(hashlib.sha256((folder / file_name).read_bytes()).hexdigest(), entry["sha256"],
                                 f"boards/{name}/{file_name} is not the file of KiCad's tag {tag}")
            # the benchmark's copy of the same design names the same licence
            bench = json.loads((ROOT / "bench" / "boards" / name / "SOURCE.json").read_text(encoding="utf-8"))
            self.assertIn(licence, bench["licence"]["licence"], f"bench/boards/{name}")

    def test_the_one_non_commercial_design_says_so_first(self):
        said = {top: json.loads((ROOT / top / "stickhub" / "SOURCE.json").read_text(encoding="utf-8"))
                for top in ("boards", "bench/boards")}
        for top, document in said.items():
            self.assertIn("NC", document["licence"]["licence"], top)
        non_commercial = []
        for top in self.NOT_CLEARED:
            for name, folder in folders(top).items():
                if (folder / "SOURCE.json").is_file():
                    words = json.loads((folder / "SOURCE.json").read_text(encoding="utf-8")).get("licence") or {}
                    if re.search(r"\bNC\b|non-?commercial", str(words.get("licence")), re.IGNORECASE):
                        non_commercial.append(f"{top}/{name}")
        self.assertEqual(non_commercial, ["boards/stickhub", "bench/boards/stickhub"])


if __name__ == "__main__":
    unittest.main()
