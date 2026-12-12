# How placement and routing results are measured (C-004, for the CHECKER's benchmark and the feature tests)

## 1. The problem in pcbx's words

v2 is judged twice: every regression row against v1.0.0's floor (routed %, DRC errors, hard rules, score), and every
feature F1-F6 by a test of its own with a number and a pass rule. The CHECKER owns the measures (K-004) and the floor;
this file is what others measure with, so that the feature scenes (C-701) are built on measures that exist elsewhere,
not on ones invented to pass. Serves the benchmark (K-002, K-003), the feature tests (K-004, C-701) and the dashboard.

## 2. Methods found

| Method | Where it comes from | What it does | What it costs | Source |
|---|---|---|---|---|
| 1 Validity first, then a weighted sum | chip routing contests (ISPD 2018/2019 detailed routing) | a solution with an OPEN NET is invalid, whatever else it has; a valid one gets a raw score = 500 x each of short area, spacing and min-area violations + 2 x vias + 0.5 x wirelength + small terms (out of guide, off track, wrong way); the run time moves the score by at most +-10 % (0.02 x log2(time / median)) | weights are one technology's; the ORDER is the lesson: connectivity > rule violations > vias > length > time | ispd.cc/contests/18, /19 metric_and_ranking.pdf |
| 2 Lexical order | chip global routing contest (ISPD 2008) | rank by total overflow, then max overflow, then wirelength x (1 + 0.04 log2(cpu / median)); one via = one unit of length | no weights to argue about; a later criterion can never buy back an earlier one | ispd.cc/contests/08 |
| 3 Overflow as a routability proof | chip floorplans and global routers (ISPD 2008, ISPD 2024 GPU contest) | demand against capacity per region and layer; overflow 0 = the plan can be routed; the 2024 contest prices overflow as weight x e^(s (demand - capacity)) | a coarse grid, seconds; says nothing of pads as obstacles | ISPD 2024/25 contest description |
| 4 Route it and count | PCB placement research (Cypress ISPD 2025, NS-Place, SA-PCB) | a placement is judged by an autorouter run on it (FreeRouting): routability = routed pin pairs / all, routed track length, plus HPWL and net crossings as the cheap forecast | one router run per placement; the router's limits are part of the number | Cypress paper; github.com/NVlabs/Cypress |
| 5 Clean pass | PCB routing benchmarks (PCBench, OmniRouting, PCBWorld, PCBBenchmarks ASP-DAC 2021) | per board: net or pad-pair routability, DRC violations, wirelength, vias, layers, run time; a board is a CLEAN PASS only when fully routed with zero violations - counted over the set | the judge must be a real DRC | PCBench (MIT); OmniRouting; Lin et al. ASP-DAC 2021 |
| 6 Completion and conflicts | commercial autorouters (Specctra / Allegro PCB Router, Situs), FreeRouting 2 | completion % = routed connections / all; conflicts split into crossing and clearance; vias; routed length against Manhattan length (detour ratio); FreeRouting: a router score 0-1000 (completion, clearance violations) and an optimizer score 0-1000 (copper against a lower bound from the placement) | the tools' own word - no outside judge | Specctra log; Altium Situs docs; freerouting docs/settings.md |
| 7 Measured against allowed | commercial PCB tool (Quilter "physics rule checks") | every check prints the measured value and the allowed range: pass, fail, or COULD NOT RUN (the board is not routed far enough to measure) | a third state that keeps "not measured" from reading as "passed" | docs.quilter.ai |
| 8 Ratios to a baseline, with tolerances | FPGA place and route (VTR / Titan regression) | each metric of a run is divided by the golden run's; a pass-requirement file gives the range per metric - `Range(0.90,1.10)`, or `RangeAbs(0.80,1.40,2)`: inside the ratio range OR within an absolute difference (small numbers are noisy); set results are geometric means of ratios; seeds averaged, same machine and load | one file of ranges; needs the noise band measured first | docs.verilogtorouting.org pass_requirements |
| 9 Limits derived from a reference run | chip flow CI (OpenROAD-flow-scripts, until its dashboard) | `genRuleFile.py` makes a limit per metric from a reference run by padding (percent, absolute, per clock period); `checkMetadata.py` fails the CI run on the first metric outside | generated, so nobody hand-tunes a limit to pass | OpenROAD-flow-scripts `flow/util` |
| 10 Penalised time | solver competitions (SAT: PAR-2) | a run that hits its time limit counts as twice the limit; an unsolved case can never look fast | one line | SAT competition rules |
| 11 Performance profiles | optimisation benchmarking (Dolan and More 2002) | for each tool the share of cases it solves within a factor t of the best tool; one curve per tool, no averaging over unlike cases | a plot; fits few, very different boards better than a mean | Math. Programming 91 |
| 12 Displacement | chip legalisation contests (ICCAD 2017, ISPD 2015) | small moves are judged by average and maximum displacement of the cells and the change of wirelength, with penalties for rule violations left | trivial to compute | iccad-contest.org 2017 problem C |
| 13 Escape rate | BGA / fan-out research (FanoutNet AAAI 2023, escape-routing papers) | pins that reach the edge of the part's region / pins with a net; layers used; vias per pin | per part | AAAI 37(7) |
| 14 Matching error | length-matching routing research; KiCad 9's DRC | per group the largest deviation from the target against the tolerance; the added length; KiCad itself reports `length_out_of_range` and `skew_out_of_range` (track + arc length, via height) | the judge already measures it | Lin et al.; KiCad DRC |
| 15 Rule checks of layout physics | open tools (KiCad custom rules, emi-analyzer, KiCAD_Custom_DRC, JITX layout checks) | decoupling distance IC pin - capacitor, return path under fast tracks, uncoupled pair length, via stubs; JITX estimates DC drop with a grid solver | each is one more check with its own threshold | KiCad docs; repositories (search summary) |
| 16 v1's own score | pcbx v1.0.0 `bench/score.py` (frozen) | per row: routed 0.50, DRC 0.15, engineering checks 0.20, critical nets 0.10, vias 0.05; KiCad's DRC and connectivity are the judge; integrity first (netlist untouched, locked parts unmoved, nothing outside the board) | exists; the floor is written in these numbers | `bench/score.py` |

## 3. The ONE chosen, and why

**Validity first, then every number as "measured against allowed" with a measured noise band** - methods 1 and 2's
order, method 7's three states, method 8's ranges against the floor. In one sentence: a row or a feature test is first
VALID or not (KiCad's connectivity and DRC, the hard rules, integrity - the judge v1 has), and only a valid result is
compared, number by number, with what is allowed; "could not be measured" is its own state and never a pass.

- **Regression rows** keep v1's frozen score (method 16) - the floor is written in it. The comparison with the
  floor is per row and per number, EACH NUMBER FOR ITSELF (D-033, 2026-12-07 - it corrects the lexical order of
  method 2 that this file chose first): a row is BELOW the floor when ANY of the three is worse - a hard-rule break
  more, a DRC error more, or routed % lower - and ABOVE only when none is worse and one is better. A gain on one
  never buys back a loss on another: the lexical reading called a row with 'DRC errors 1 -> 0, routed 77.8 -> 50.0 %'
  above the floor (BUILDER-C's plant on bench/floor.py, K-003), and the owner's order is 'worse on a hard rule, on
  DRC errors or on routed % is not kept'. DRC errors and hard-rule breaks have NO band: one more is worse. A band
  exists ONLY for routed % and the score, and only on a row whose result moves between v1.0.0's own repeats: the
  CHECKER measures it and writes it per row (the form is method 8's `RangeAbs`: inside the ratio band OR within an
  absolute step). The SCORE is shown beside the three and is no verdict: a score that falls beyond its band while
  the three hold is named (`score_fell`), nothing more. The coordinator's bar on this choice: D-022 as corrected
  by D-033; built in bench/floor.py (K-003, K-012).
- **Feature tests** print for every measure: the value, the allowed range, pass / fail / could not run, and the
  source of the range (the registry's record, F6). The measures themselves are borrowed (section 4's table).
- **Sets** are reported as counts first - rows at or above the floor, clean passes (method 5) - and only then as
  means; time uses PAR-2 (method 10) so that a row that ran into its limit never reads as fast.
Why not a new weighted sum for v2 (method 1's way): weights invite tuning, v1's floor exists in v1's score, and five
days leave no time to calibrate another one. Why not HPWL or overflow as the judge (methods 3, 4): on a board pads,
through-hole vias and wide power tracks decide, and the engine can route - so the proof is the routed, DRC-clean
board. Overflow stays what it is in chip flows: a fast gate BEFORE the expensive proof (BUILDER-A's flow pre-check).
**Fallback** where the noise band of a row is wider than the gain a feature can show: the feature is judged on its own
scenes (small, deterministic, no time limit reached), and the row only has to stay inside its band.

## 4. The measures per feature (what the CHECKER can take; K-004 decides)

| Feature | Measure (definition) | Borrowed from | Allowed (proposal) |
|---|---|---|---|
| F1 areas | routed pad pairs inside the area / all of them; new DRC errors; exits reached = nets that leave the area and arrive at their boundary pin / all leaving nets; accepted = the proof (route + KiCad DRC) says so | 4, 5 (clean pass), 13 | 100 %; 0; 100 %; else the failing nets with reasons |
| F1 pre-check | overflow of the area's capacity estimate (demand - capacity per cut) | 3 | 0 before the proof is tried; reported, never a pass by itself |
| F2 power regions | pieces of copper per rail and layer (KiCad's fill); rail vias under their own rail's copper / rail vias; least width on every way from source to load against the IPC-2152 width of the current through it | 15 (JITX), kicad-splitplane's coverage figure | 1; 100 %; ratio >= 1.0 |
| F3 fan-out | escape rate = pins with a net that got a legal via or lane / pins with a net; vias per escaped pin; via sites left free for the area router | 13 | the registry's target per package; could not run where the part is not placed |
| F4 length tuning | per group max abs(length - target) / tolerance, lengths as KiCad's DRC counts them; added length / length before; meander amplitude and spacing against the registry's rule | 14 | <= 1.0; reported; inside the rule |
| F5 small moves | parts moved; average and maximum displacement in mm; connections closed or DRC errors removed per move; a moved part that is locked or carries the outline | 12 | within the registry's limit (v1: 1.0 mm in a route run); gain > 0; 0 |
| F6 interface | records with origin and reason / records read; commands whose stdout is exactly one JSON document / commands | section 3 of `parameters_and_interface.md` | 100 %; 100 % |
| every feature | the row's own numbers against the floor | 2, 8 | no hard-rule break and no DRC error more; routed % and score inside the row's band |

## 5. What does not fit a PCB

- Chip contests weigh violations by AREA of the short and count thousands of nets; a board has 50 to 2000
  connections and KiCad counts violations by item - weights do not transfer, the order does.
- HPWL and net crossings assume point pins and free space; parts of every size, through-hole vias that block every
  layer and tracks of 0.15 to 5 mm make them a forecast only. The routed length is measured, the forecast reported.
- A geometric mean over 51 very different rows hides a row that fell; contests rank many tools on many cases, pcbx
  compares ONE engine with its own floor - per-row gates come first, means last.
- "Could not run" is common on boards: a length group cannot be measured before both ends are routed, a region
  before its vias exist. Method 7's third state is taken for every feature measure.
- Time limits are wall clock on one PC: a timed run has the PC alone (the swarm's one rule), else the band is unknown.

## 6. Sources

- ISPD 2008 global routing contest page; ISPD 2018 and 2019 "metrics and ranking" PDFs; ISPD 2024/2025 GPU global
  routing contest - search summaries of the formulas and weights quoted above.
- Cypress (Zhang et al., ISPD 2025; github.com/NVlabs/Cypress); Net Separation-Oriented PCB Placement (arXiv 2210.14259);
  Lin et al., "A Unified PCB Routing Algorithm ..." (ASP-DAC 2021); FanoutNet (AAAI 2023) - search summaries.
- PCBench (github.com/PCBench/PCBench, MIT), OmniRouting (omnieda.com/routing), PCBWorld-Bench (deeppcb.com),
  DAC-2020-Submission-1703/PCB-Benchmarks - search summaries; none of these boards is used.
- Specctra log format; Altium Situs documentation; FreeRouting `docs/settings.md` and release notes - search summaries.
- Quilter documentation (design review, physics rule checks) - search summary.
- VTR documentation: pass requirements, `parse_vtr_task`, developer guide (QoR comparison) - search summaries.
- OpenROAD-flow-scripts `flow/util/genRuleFile.py`, `checkMetadata.py`, Metrics page - search summary.
- ICCAD 2017 CAD contest problem C; ISPD 2015 contest benchmark description - search summaries.
- KiCad custom-rule constraints (docs.kicad.org); emi-analyzer, KiCAD_Custom_DRC, JITX layout checks - search summaries.
- pcbx v1.0.0 `bench/score.py` (read: weights, scored DRC types, integrity), BUILDER-A's leads (work/BUILDER-A/research/raw
  a001_q09, q19, q26). Raw answers with links: `work/BUILDER-C/research/raw/c004_q01 ... c004_q10`.

## 7. Licences

No code and no benchmark data are borrowed: definitions of measures only (contest rules, papers, documentation).
PAR-2 and performance profiles are published methods without a licence question. v1's `bench/score.py` is pcbx's own.

## 8. THE CHOICE, in five lines

1. Valid first (KiCad connectivity and DRC, hard rules, integrity), then numbers; an open or broken result is never averaged in.
2. Regression rows: v1's frozen score; per row the three numbers each for itself - hard-rule breaks and DRC errors
   with NO band (one more is worse), routed % inside the band the CHECKER measures per row from v1.0.0's own
   repeats: BELOW when ANY of the three is worse, above only when none is worse and one is better; the score is
   named where it falls and is no verdict (D-022 as corrected by D-033).
3. Feature tests: section 4's borrowed measures, each printed as value / allowed / pass, fail or could not run.
4. Sets: counts of rows at the floor and of clean passes first, means second, time as PAR-2; the dashboard shows the same.
5. Built by: the CHECKER's K-004 (measures, pass rules), my C-701 (scenes that these measures can run on), day 2-3;
   tested by a planted regression and a planted "could not run" that the compare tool must name.
