"""K-222 (read-only): what moved in the human baseline between K-220 and K-222 - item by item, each with a cause.

    python bench/verify/k222_items.py [--all] [--json FILE] [--before DIR] [--now DIR]

BEFORE is the baseline of K-220 (judge c251b12a7710, judged 2026-12-02 00:14 - 00:31), kept file by file in
results/verify_data/K-222/baseline_k220/; NOW is results/baseline/ (K-222: the judge of K-221, 175a0066e5b1, and the
judge inputs frozen 2026-12-02 09:00, 27a65717c54e).

What is compared:
  1. the items of the score - check.json of the 21 references (a board's place and route row share the reference);
  2. the scores of the 39 rows and the human total;
  3. the 21 originals judged as runs - gate_check.json: the items again, the status of every hard rule, the
     findings of every break one by one, the inherited findings, the keys of the verdict;
  4. the other boards (results/baseline/other): how many items moved.

The causes the task names (coordinator 09:00, CHECKER-V 09:29):
  (a) manual spoke   N-011c: a track that joins a pad to its zone by hand is judged with the pad's connection to
                     the pour - the E10 item counts them in `manual_spokes`
  (b) naming         N-025d: other texts and the key `squeezed` in the breaks; no verdict moves
  (c) LED pad        C-703 / B-316: 12 LED pads on 8 boards carry 0.06 A instead of their net's current
  C-704              the cut-outs of a zone (public_rp2040_minimal)
A cause is given only where the data shows it; everything else is listed as NOT ATTRIBUTED.
"""
import collections
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
NOW = ROOT / "results" / "baseline"
BEFORE = ROOT / "results" / "verify_data" / "K-222" / "baseline_k220"
# CHECKER-V 09:01: the 12 pads that go from their net's current to 0.06 A - board -> net -> pads
LED = {
    "automation": {"3v3-LDO2": ["D3.2"]},
    "h743_fc": {"/GND": ["D103.1"]},
    "pic_programmer": {"GND": ["D8.1", "D9.1", "D12.1"]},
    "public_devobordo": {"GND": ["D3.1", "D4.1"]},
    "royalblue54l_feather": {"VSYS": ["D3.1"]},
    "synth_g4_6layer": {"GND": ["D1.1", "D2.1"]},
    "synth_led_2layer": {"GND": ["D1.1"]},
    "synth_led_6layer": {"GND": ["D1.1"]},
}
LED_AMPS = 0.06
CORE = ("value", "limit", "pass")
# A cause the two items cannot show by themselves, read on the board file by CHECKER-V (its message of 2026-12-02 11:38)
READ_ON_THE_BOARD = {
    ("public_devobordo", "E10", "GND"): (
        "(a) manual spoke + (c) LED pad",
        "the counts `manual_spokes` 22 and `track_pieces_in_fill` are (a); the worst place moved for (c): the 0.2 mm track "
        "at (41.6, 65.1) is the bridge from the LED pad D3.1 and carries 0.06 A now, so another piece of the same ratio "
        "2.434 is named (CHECKER-V on the board file)"),
}
# the other boards of results/baseline/other that are states of a benchmark board: their LED pads are that board's
FAMILY = {"h743_fc_checkpoints": "h743_fc"}


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def items_of(check):
    found = {}
    for entry in (check or {}).get("checks", []):
        for index, item in enumerate(entry.get("items", [])):
            key = (entry.get("id"), str(item.get("item")))
            if key in found:                       # the same name twice in one check: keep them apart by their place
                key = (entry.get("id"), f"{item.get('item')} #{index}")
            found[key] = item
    return found


def net_of(key, item):
    if item.get("net"):
        return str(item["net"])
    return key[1].split(" @ ")[0].split(" #")[0]


def cause_of_item(board, key, before, after):
    """-> (cause, why) from what the two items show."""
    if (board, key[0], key[1]) in READ_ON_THE_BOARD:
        return READ_ON_THE_BOARD[(board, key[0], key[1])]
    net = net_of(key, after)
    worst_before, worst_after = before.get("worst") or {}, after.get("worst") or {}
    led_pads = LED.get(board, {}).get(net) if key[0] in ("E10", "E11") else None
    at_led_current = after.get("amps") == LED_AMPS or worst_after.get("amps") == LED_AMPS
    if led_pads and at_led_current:
        return "(c) LED pad", f"net {net} holds {', '.join(led_pads)}: {LED_AMPS} A at this place since C-703"
    was_at_led = [pad for pad in led_pads or [] if re.search(rf"\b{re.escape(pad)}\b", f"{before.get('note')} {worst_before.get('kind')}")]
    if was_at_led:
        return "(c) LED pad", (f"the worst place was at the LED pad {', '.join(was_at_led)} ({LED_AMPS} A since C-703): "
                               f"the item names the next place")
    if after.get("manual_spokes"):                 # the judge of K-221 counts them in the item itself
        why = f"the item counts {after['manual_spokes']} manual spoke(s)"
        if worst_before.get("where") != worst_after.get("where"):
            why += (f"; worst place {worst_before.get('amps')} A ({worst_before.get('why')}) at {worst_before.get('where')}"
                    f" -> {worst_after.get('amps')} A ({worst_after.get('why')}) at {worst_after.get('where')}")
        if led_pads:
            why += f"; the net also holds the LED pad(s) {', '.join(led_pads)}"
        return "(a) manual spoke", why
    if led_pads:
        return "(c) LED pad", f"net {net} holds {', '.join(led_pads)} ({LED_AMPS} A since C-703): the item names another place"
    if board == "public_rp2040_minimal":
        return "C-704 zone cut-outs", "public_rp2040_minimal: the outline of its +3V3 zone is read with its cut-outs"
    return "NOT ATTRIBUTED", ""


def diff_items(before_file, after_file, board, family=None):
    """-> records of the items that differ between two check files of one board (family: the board whose LED pads it has)."""
    old, new = items_of(read(before_file)), items_of(read(after_file))
    records, only_before, only_now = [], [], []
    for key in sorted(set(old) | set(new)):
        before, after = old.get(key), new.get(key)
        if before is None:
            only_now.append({"board": board, "check": key[0], "item": key[1], "value": after.get("value"), "pass": after.get("pass")})
            continue
        if after is None:
            only_before.append({"board": board, "check": key[0], "item": key[1], "value": before.get("value"), "pass": before.get("pass")})
            continue
        if before == after:
            continue
        fields = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))
        cause, why = cause_of_item(family or board, key, before, after)
        records.append({
            "board": board, "check": key[0], "item": key[1],
            "moved": "value" if any(name in CORE for name in fields) else "other fields",
            "fields": fields, "cause": cause, "why": why,
            "value": [before.get("value"), after.get("value")], "limit": [before.get("limit"), after.get("limit")],
            "pass": [before.get("pass"), after.get("pass")], "amps": [before.get("amps"), after.get("amps")],
            "manual_spokes": [before.get("manual_spokes"), after.get("manual_spokes")],
            "note": [before.get("note"), after.get("note")],
        })
    return records, only_before, only_now, len(new)


def finding_head(text):
    """A finding of a break without what it is compared with on the input and without the copper that is blamed."""
    head = str(text).split(" (zone of the input")[0].split(";")[0]
    return re.sub(r" with \d+ manual spoke\(s\) of the pad \(N-011c\)", "", head)


def finding_place(text):
    """The same finding wherever its pad group or its width moved a little: net + kind + layer + point."""
    head = finding_head(text)
    head = re.sub(r" and \d+ more", "", head)
    return re.sub(r": [0-9.]+ mm.*$", "", head)


SPOKE_IN_TEXT = re.compile(r" with (\d+) manual spoke\(s\) of the pad \(N-011c\)")
NET_IN_FINDING = re.compile(r"^(.*?) (?:fill at |neck in the fill |on [A-Za-z0-9.]+ at \(|at \()")


def net_of_finding(text):
    """The net a finding of HR-PWR-01 begins with ('<net> on B.Cu at (', '<net> fill at pad', '<net> at (' ...)."""
    found = NET_IN_FINDING.match(str(text))
    return found.group(1) if found else None


def cause_of_finding(board, text, spokes_by_net, inherited_now, pair=None):
    """-> (cause, why) for a finding of HR-PWR-01 that is gone, new, or read anew (pair = its text now)."""
    net = net_of_finding(text)
    led_pads = LED.get(board, {}).get(net, [])
    named_led = [pad for pad in led_pads if re.search(rf"pad {re.escape(pad)}\b", str(text))]
    if named_led:
        return "(c) LED pad", f"the finding is at the LED pad {', '.join(named_led)} ({LED_AMPS} A since C-703)"
    if led_pads and "via(s)" in str(text) and pair is None:
        return "(c) LED pad", f"net {net} holds {', '.join(led_pads)}: the via carries {LED_AMPS} A since C-703"
    if pair is not None and SPOKE_IN_TEXT.search(str(pair)):
        return "(a) manual spoke", "the finding itself names the manual spoke(s) of the pad now (N-011c)"
    heir = inherited_now.get(finding_place(text))
    if pair is None and heir and SPOKE_IN_TEXT.search(heir):
        return "(a) manual spoke", f"the same place is inherited now, with its manual spoke: {heir[:160]}"
    if spokes_by_net.get(net):
        if pair is not None:
            return "(a) manual spoke", f"net {net} has manual spokes ({spokes_by_net[net]}): the same place, its width read anew"
        if "(mesh)" in str(text):
            return "(a) manual spoke", f"net {net} has manual spokes ({spokes_by_net[net]}): the track piece is no mesh any more"
        return "(a) manual spoke ?", f"net {net} has manual spokes ({spokes_by_net[net]}); the finding is no '(mesh)' one"
    return "NOT ATTRIBUTED", ""


def diff_gate(before_file, after_file, board):
    old, new = read(before_file) or {}, read(after_file) or {}
    old_gate, new_gate = old.get("gate") or {}, new.get("gate") or {}
    spokes_by_net = {}
    for key, item in items_of(new).items():
        if key[0] == "E10" and item.get("manual_spokes"):
            spokes_by_net[net_of(key, item)] = f"{item['manual_spokes']} counted by its E10 item"
    texts_now = [str(item) for entry in new_gate.get("breaks", []) if entry.get("rule") == "HR-PWR-01" for item in entry.get("items") or []]
    texts_now += [str(entry.get("detail")) for entry in new_gate.get("inherited", []) if entry.get("rule") == "HR-PWR-01"]
    named = collections.Counter()
    for text in texts_now:
        if SPOKE_IN_TEXT.search(text):
            named[net_of_finding(text)] += 1
    for net, count in named.items():
        spokes_by_net.setdefault(net, f"named in {count} finding(s) of HR-PWR-01 now")
    inherited_now = {finding_place(entry.get("detail")): str(entry.get("detail")) for entry in new_gate.get("inherited", [])
                     if entry.get("rule") == "HR-PWR-01"}
    rules_before = {entry["id"]: entry for entry in old.get("hard_rules", [])}
    rules_after = {entry["id"]: entry for entry in new.get("hard_rules", [])}
    status_moved = {rule: [(rules_before.get(rule) or {}).get("status"), (rules_after.get(rule) or {}).get("status")]
                    for rule in sorted(set(rules_before) | set(rules_after))
                    if (rules_before.get(rule) or {}).get("status") != (rules_after.get(rule) or {}).get("status")}
    text_moved = sorted(rule for rule in set(rules_before) & set(rules_after)
                        if rules_before[rule].get("detail") != rules_after[rule].get("detail"))
    breaks_before = {entry["rule"]: entry for entry in old_gate.get("breaks", [])}
    breaks_after = {entry["rule"]: entry for entry in new_gate.get("breaks", [])}
    rules = []
    for rule in sorted(set(breaks_before) | set(breaks_after)):
        before, after = breaks_before.get(rule) or {}, breaks_after.get(rule) or {}
        exact_before = collections.Counter(str(item) for item in before.get("items") or [])
        exact_after = collections.Counter(str(item) for item in after.get("items") or [])
        heads_before = collections.Counter(finding_head(item) for item in before.get("items") or [])
        heads_after = collections.Counter(finding_head(item) for item in after.get("items") or [])
        gone = list((heads_before - heads_after).elements())
        came = list((heads_after - heads_before).elements())
        whole_now = {}                              # the head of a finding -> its whole text now (with its spokes)
        for item in after.get("items") or []:
            whole_now.setdefault(finding_head(item), str(item))
        same_order_only = sorted(exact_before.elements()) == sorted(exact_after.elements()) and \
            [str(item) for item in before.get("items") or []] != [str(item) for item in after.get("items") or []]
        changed, findings = [], []
        places_new = collections.defaultdict(list)
        for text in came:
            places_new[finding_place(text)].append(text)
        for text in gone:
            twins = places_new.get(finding_place(text))
            if twins:
                other = twins.pop(0)
                came.remove(other)
                cause, why = cause_of_finding(board, text, spokes_by_net, inherited_now, pair=whole_now.get(other, other))
                changed.append({"before": text, "now": other, "cause": cause, "why": why})
            else:
                cause, why = cause_of_finding(board, text, spokes_by_net, inherited_now)
                findings.append({"what": "gone", "finding": text, "cause": cause, "why": why})
        for text in came:
            cause, why = cause_of_finding(board, text, spokes_by_net, inherited_now)
            findings.append({"what": "new", "finding": text, "cause": cause, "why": why})
        rules.append({
            "rule": rule, "findings": [before.get("findings"), after.get("findings")],
            "listed": [len(before.get("items") or []), len(after.get("items") or [])],
            "capped": [before.get("items_capped"), after.get("items_capped")],
            "same_text": sum((exact_before & exact_after).values()),
            "same_finding": sum((heads_before & heads_after).values()),
            "other_order_only": same_order_only,
            "keys_new": sorted(set(after) - set(before)), "keys_gone": sorted(set(before) - set(after)),
            "changed": changed, "gone_or_new": findings,
        })
    inherited_before = collections.Counter(finding_head(entry.get("detail")) for entry in old_gate.get("inherited", []))
    inherited_after = collections.Counter(finding_head(entry.get("detail")) for entry in new_gate.get("inherited", []))
    exact_inherited_before = collections.Counter(str(entry.get("detail")) for entry in old_gate.get("inherited", []))
    exact_inherited_after = collections.Counter(str(entry.get("detail")) for entry in new_gate.get("inherited", []))
    verdict_keys = sorted(key for key in set(old_gate) | set(new_gate)
                          if key not in ("breaks", "inherited", "input", "profile_from") and old_gate.get(key) != new_gate.get(key))
    planes_before, planes_after = old_gate.get("ground_planes") or {}, new_gate.get("ground_planes") or {}
    return {
        "board": board, "ok": [old_gate.get("ok"), new_gate.get("ok")],
        "broken": [sorted(breaks_before), sorted(breaks_after)],
        "status_moved": status_moved, "rule_texts_moved": text_moved, "rules": rules,
        "inherited_total": [old_gate.get("inherited_total"), new_gate.get("inherited_total")],
        "inherited_listed": [sum(inherited_before.values()), sum(inherited_after.values())],
        "inherited_same_text": sum((exact_inherited_before & exact_inherited_after).values()),
        "inherited_same_finding": sum((inherited_before & inherited_after).values()),
        "inherited_gone": list((inherited_before - inherited_after).elements()),
        "inherited_new": list((inherited_after - inherited_before).elements()),
        "verdict_keys_moved": verdict_keys,
        "ground_planes_keys_new": sorted(set(planes_after) - set(planes_before)),
        "ground_planes_old_keys_moved": sorted(key for key in planes_before if planes_before.get(key) != planes_after.get(key)),
    }


def judge_inputs_moved(before_file, after_file):
    old, new = (read(before_file) or {}).get("judge_inputs") or {}, (read(after_file) or {}).get("judge_inputs") or {}
    return sorted(key[:-len("_sha256")] for key in set(old) | set(new) if key.endswith("_sha256") and old.get(key) != new.get(key))


def main(argv):
    show_all = "--all" in argv
    out = pathlib.Path(argv[argv.index("--json") + 1]) if "--json" in argv else None
    before_root = pathlib.Path(argv[argv.index("--before") + 1]) if "--before" in argv else BEFORE
    now_root = pathlib.Path(argv[argv.index("--now") + 1]) if "--now" in argv else NOW
    rows = json.loads((ROOT / "bench" / "manifest.json").read_text(encoding="utf-8"))["rows"]
    route_rows = [row for row in rows if row["stage"] == "route"]
    old_baseline, new_baseline = read(before_root / "baseline.json") or {}, read(now_root / "baseline.json") or {}

    def judges(document):
        found = collections.Counter(str(entry.get("judge"))[:12] for entry in (document.get("rows") or {}).values())
        found.update(str(entry.get("judge"))[:12] for entry in (document.get("gate") or {}).values())
        return dict(found)

    print(f"before: {before_root} - judge fingerprints {judges(old_baseline)}")
    print(f"now:    {now_root} - judge fingerprints {judges(new_baseline)}")

    # ---- 1. the items of the score
    records, only_before, only_now, total = [], [], [], 0
    inputs_moved = {}
    for row in route_rows:
        found, gone, came, count = diff_items(before_root / row["id"] / "check.json", now_root / row["id"] / "check.json", row["board"])
        records += found
        only_before += gone
        only_now += came
        total += count
        inputs_moved[row["board"]] = judge_inputs_moved(before_root / row["id"] / "check.json", now_root / row["id"] / "check.json")
    value_moved = [record for record in records if record["moved"] == "value"]
    other_moved = [record for record in records if record["moved"] == "other fields"]
    totals_by_check = collections.Counter()
    for row in route_rows:
        for key in items_of(read(now_root / row["id"] / "check.json")):
            totals_by_check[key[0]] += 1
    print(f"\n1. THE ITEMS OF THE SCORE: {total} items on {len(route_rows)} references")
    per_check = collections.Counter(record["check"] for record in value_moved)
    print("   moved in value, limit or pass: " + (", ".join(f"{check} {count} of {totals_by_check[check]}"
                                                           for check, count in sorted(per_check.items())) or "none"))
    for record in value_moved:
        print(f"     {record['board']:22s} {record['check']:4s} {record['item'][:34]:34s} value {record['value'][0]} -> {record['value'][1]}"
              f"  pass {record['pass'][0]} -> {record['pass'][1]}  [{record['cause']}]")
    print(f"   by cause: {dict(collections.Counter(record['cause'] for record in value_moved))}")
    print(f"   changed side: {sum(1 for record in value_moved if record['pass'][0] != record['pass'][1])}")
    print(f"   moved in other fields only (same value, limit and pass): {len(other_moved)}; by fields: "
          + ", ".join(f"{count} x {'+'.join(fields)}" for fields, count in
                      collections.Counter(tuple(record['fields']) for record in other_moved).most_common()))
    print(f"   by cause: {dict(collections.Counter(record['cause'] for record in other_moved))}")
    if show_all:
        for record in other_moved:
            print(f"     {record['board']:22s} {record['check']:4s} {record['item'][:34]:34s} {'+'.join(record['fields'])}  [{record['cause']}]")
    print(f"   items only before: {len(only_before)}; only now: {len(only_now)}")
    led_seen = collections.Counter(record["board"] for record in records if "(c) LED pad" in record["cause"])
    print("   LED boards and their items that moved for (c): "
          + ", ".join(f"{board} {led_seen.get(board, 0)}" for board in LED))
    print("   judge inputs that differ (by the hashes the two check.json carry): "
          + ", ".join(f"{name} on {count} boards" for name, count in
                      sorted(collections.Counter(name for names in inputs_moved.values() for name in names).items())))

    # ---- 2. the scores
    scores = []
    for row in rows:
        old_score, new_score = read(before_root / row["id"] / "score.json") or {}, read(now_root / row["id"] / "score.json") or {}
        scores.append({"row": row["id"], "score": [old_score.get("score"), new_score.get("score")],
                       "engineering_score": [old_score.get("engineering_score"), new_score.get("engineering_score")],
                       "unconnected": [old_score.get("unconnected"), new_score.get("unconnected")],
                       "drc_errors": [old_score.get("drc_errors"), new_score.get("drc_errors")],
                       "routed_pct": [old_score.get("routed_pct"), new_score.get("routed_pct")]})
    changed = [entry for entry in scores if any(entry[name][0] != entry[name][1]
                                                for name in ("score", "engineering_score", "unconnected", "drc_errors"))]
    print(f"\n2. THE SCORES: rows whose score, engineering score, unconnected or DRC errors moved: {len(changed)} of {len(scores)}")
    for entry in changed:
        print(f"     {entry['row']:32s} score {entry['score'][0]} -> {entry['score'][1]}  engineering "
              f"{entry['engineering_score'][0]} -> {entry['engineering_score'][1]}  unconnected {entry['unconnected'][0]} -> "
              f"{entry['unconnected'][1]}  DRC {entry['drc_errors'][0]} -> {entry['drc_errors'][1]}")
    total_before = sum(entry["score"][0] or 0.0 for entry in scores) / len(scores)
    total_after = sum(entry["score"][1] or 0.0 for entry in scores) / len(scores)
    routed = [entry for entry in scores if (entry["routed_pct"][1] or 0.0) > 0.0]
    routed_before = sum(entry["score"][0] or 0.0 for entry in routed) / max(1, len(routed))
    routed_after = sum(entry["score"][1] or 0.0 for entry in routed) / max(1, len(routed))
    print(f"   human total over {len(scores)} rows: {total_before:.3f} -> {total_after:.3f}; over the {len(routed)} rows whose "
          f"reference is routed: {routed_before:.3f} -> {routed_after:.3f}")

    # ---- 3. the 21 originals judged as runs
    gates, gate_items_like_reference, gate_items_other = [], 0, []
    reference_by_key = {(record["board"], record["check"], record["item"]): record for record in records}
    for row in route_rows:
        before_file, after_file = before_root / row["id"] / "gate_check.json", now_root / row["id"] / "gate_check.json"
        if read(before_file) is None and read(after_file) is None:
            continue
        gates.append(diff_gate(before_file, after_file, row["board"]))
        found, _gone, _came, _count = diff_items(before_file, after_file, row["board"])
        for record in found:
            twin = reference_by_key.get((record["board"], record["check"], record["item"]))
            if twin is not None and twin["fields"] == record["fields"] and twin["value"] == record["value"]:
                gate_items_like_reference += 1
            else:
                gate_items_other.append(record)
    print(f"\n3. THE {len(gates)} ORIGINALS JUDGED AS RUNS: pass {sum(1 for gate in gates if gate['ok'][0] is True)} -> "
          f"{sum(1 for gate in gates if gate['ok'][1] is True)}, refused {sum(1 for gate in gates if gate['ok'][0] is False)} -> "
          f"{sum(1 for gate in gates if gate['ok'][1] is False)}; verdicts that changed side: "
          f"{sum(1 for gate in gates if gate['ok'][0] != gate['ok'][1])}; boards whose set of broken rules moved: "
          f"{sum(1 for gate in gates if gate['broken'][0] != gate['broken'][1])}; rules whose status moved: "
          f"{sum(len(gate['status_moved']) for gate in gates)}")
    print(f"   items of the gate's own check that moved exactly like the reference's: {gate_items_like_reference}; otherwise: "
          f"{len(gate_items_other)}")
    by_cause = collections.Counter()
    for gate in gates:
        for rule in gate["rules"]:
            moved = rule["findings"][0] != rule["findings"][1] or rule["changed"] or rule["gone_or_new"]
            if not moved and not rule["other_order_only"]:
                continue
            if rule["other_order_only"]:
                print(f"     {gate['board']:22s} {rule['rule']:10s} findings {rule['findings'][0]} -> {rule['findings'][1]}: the same "
                      f"findings in another order (KiCad's list)")
                continue
            print(f"     {gate['board']:22s} {rule['rule']:10s} findings {rule['findings'][0]} -> {rule['findings'][1]}; the same finding "
                  f"{rule['same_finding']} (the same text {rule['same_text']}); gone "
                  f"{sum(1 for entry in rule['gone_or_new'] if entry['what'] == 'gone')}, new "
                  f"{sum(1 for entry in rule['gone_or_new'] if entry['what'] == 'new')}, the same place read anew {len(rule['changed'])}")
            for entry in rule["gone_or_new"]:
                by_cause[entry["cause"]] += 1
                if show_all or entry["cause"] in ("NOT ATTRIBUTED", "(a) manual spoke ?"):
                    print(f"         {entry['what']:4s} {entry['finding'][:150]}  [{entry['cause']}]")
            for entry in rule["changed"]:
                by_cause["read anew: " + entry["cause"]] += 1
                if show_all or entry["cause"] in ("NOT ATTRIBUTED", "(a) manual spoke ?"):
                    print(f"         was  {entry['before'][:150]}")
                    print(f"         now  {entry['now'][:150]}  [{entry['cause']}]")
    print(f"   findings gone or new, by cause: {dict(by_cause)}")
    reworded = sum(rule["same_finding"] - rule["same_text"] for gate in gates for rule in gate["rules"])
    with_squeezed = sum(1 for gate in gates for rule in gate["rules"] if "squeezed" in rule["keys_new"])
    print(f"   (b) findings that are the same and read otherwise: {reworded}; breaks with the new key `squeezed`: {with_squeezed} of "
          f"{sum(len(gate['rules']) for gate in gates)}; verdicts with new keys in `ground_planes`: "
          f"{sum(1 for gate in gates if gate['ground_planes_keys_new'])} of {len(gates)} "
          f"({sorted({key for gate in gates for key in gate['ground_planes_keys_new']})}); an old key of it moved on "
          f"{sum(1 for gate in gates if gate['ground_planes_old_keys_moved'])}")
    for gate in gates:
        if gate["inherited_total"][0] != gate["inherited_total"][1] or gate["inherited_gone"] or gate["inherited_new"]:
            print(f"     {gate['board']:22s} inherited {gate['inherited_total'][0]} -> {gate['inherited_total'][1]} (listed "
                  f"{gate['inherited_listed'][0]} -> {gate['inherited_listed'][1]}): the same finding {gate['inherited_same_finding']} "
                  f"(the same text {gate['inherited_same_text']}), gone {len(gate['inherited_gone'])}, new {len(gate['inherited_new'])}")
            if show_all:
                for text in gate["inherited_gone"]:
                    print(f"         gone {text[:150]}")
                for text in gate["inherited_new"]:
                    print(f"         new  {text[:150]}")
    other_keys = collections.Counter(key for gate in gates for key in gate["verdict_keys_moved"])
    print(f"   keys of the verdict that differ, with the count of boards: {dict(other_keys)}")

    # ---- 4. the other boards
    others = []
    other_root = now_root / "other"
    for path in sorted(other_root.rglob("check.json")) if other_root.is_dir() else []:
        name = path.parent.relative_to(other_root).as_posix()
        found, gone, came, count = diff_items(before_root / "other" / name / "check.json", path, name,
                                              family=FAMILY.get(name.split("/")[0]))
        others.append({"board": name, "items": count, "moved_in_value": sum(1 for record in found if record["moved"] == "value"),
                       "moved_in_other_fields": sum(1 for record in found if record["moved"] == "other fields"),
                       "only_before": len(gone), "only_now": len(came),
                       "value_records": [record for record in found if record["moved"] == "value"]})
    print(f"\n4. THE OTHER BOARDS: {len(others)} judged; items that moved in value on "
          f"{sum(1 for entry in others if entry['moved_in_value'])} of them; by cause: "
          f"{dict(collections.Counter(record['cause'] for entry in others for record in entry['value_records']))}")
    for entry in others:
        if entry["moved_in_value"] or entry["only_before"] or entry["only_now"]:
            print(f"     {entry['board']:44s} value {entry['moved_in_value']}, other fields {entry['moved_in_other_fields']}, only before "
                  f"{entry['only_before']}, only now {entry['only_now']}")
            for record in entry["value_records"]:
                print(f"         {record['check']:4s} {record['item'][:40]:40s} {record['value'][0]} -> {record['value'][1]}  pass "
                      f"{record['pass'][0]} -> {record['pass'][1]}  [{record['cause']}]")

    not_attributed = [record for record in records if record["cause"] == "NOT ATTRIBUTED"]
    print(f"\nNOT ATTRIBUTED among the items of the score: {len(not_attributed)}")
    for record in not_attributed:
        print(f"     {record['board']} {record['check']} {record['item']} fields {record['fields']}")
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "before": {"folder": before_root.relative_to(ROOT).as_posix() if before_root.is_relative_to(ROOT) else str(before_root),
                       "judges": judges(old_baseline), "updated": old_baseline.get("updated")},
            "now": {"folder": now_root.relative_to(ROOT).as_posix() if now_root.is_relative_to(ROOT) else str(now_root),
                    "judges": judges(new_baseline), "updated": new_baseline.get("updated")},
            "items_compared": total, "items": records, "items_only_before": only_before, "items_only_now": only_now,
            "judge_inputs_moved": inputs_moved, "scores": scores,
            "human_total": [round(total_before, 3), round(total_after, 3)],
            "human_total_routed_rows": [round(routed_before, 3), round(routed_after, 3), len(routed)],
            "gates": gates, "gate_items_like_reference": gate_items_like_reference, "gate_items_otherwise": gate_items_other,
            "other_boards": others,
        }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
