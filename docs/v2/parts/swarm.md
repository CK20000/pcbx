<!-- DRAFT of 12-10 12:00 (the coordinator): the figures are placeholders and fill themselves; the last paragraph is finished on 12-12 -->
Six chats built v2 from {{number:swarm.started}} on: a coordinator, three builders (BUILDER-A for F1 and F5; BUILDER-B for F2, F3
and the router's side of F4; BUILDER-C for F6, the parameter calculation, the feature scenes and the candidates carried over
from v1) and two checkers - the second one was made on the first evening, when the verifications had begun to queue. They
share one folder and speak through one tool that writes every shared file under a lock. Nothing goes into the tree without
the stamp of a different agent; a stamped change is moved by the tool itself, merged where the tree changed under it, and
a change that alters what the engine does lands behind a switch of its own that stays off until its rows have run.

In figures: {{number:swarm.tasks}} tasks were cut; {{number:swarm.tasks_complete}} are in the tree by a stamped record; {{number:swarm.tasks_closed}} were closed by the
coordinator's hand - runs that were dropped or had simply ended, cards put off to the next round (section 5 lists what is left for it),
and this report at its last reading; open as the report is built: {{number:swarm.tasks_open}} (the sync into the repository, which waits for the
owner's word). The checkers
gave {{number:swarm.verdicts}} verdicts, {{number:swarm.verdicts_fail}} of them ({{number:swarm.verdicts_fail_percent}} %) a fail that sent the change
back. {{number:swarm.jobs}} jobs ran hidden on the one PC, {{number:swarm.moves}} records moved into the tree, {{number:swarm.decisions}} decisions
of five lines at most were written and {{number:swarm.orders}} orders of the owner carried out.

The benchmark's timed runs had the PC alone for {{number:swarm.timed_run_hours}} hours in {{number:swarm.timed_runs}} runs - the builders wrote
code and tests meanwhile and ran them when the PC was free. The owner paused the swarm {{number:swarm.pauses}} times, for
{{number:swarm.pause_hours}} hours in all; the plan's end moved by those hours.

What the method caught that a single pass would not have. Two changes that had each passed their own check failed together on one board; only the run of all of them side by side showed it, and from then on every night ran the waiting switches together and apart. When the PC's clock speed changed on the second day, v1.0.0's reference rows were measured again instead of being held against old seconds. When the drive ran full on the fourth day, every red result of that half hour was thrown away and run again. Where a builder's measurement and the judge disagreed, the judge's own reading was made exact first (four changes of the judge, each with the floor before and after). On the last evening a check from a fresh clone found that a clone did not hold the bytes the benchmark pins - 600 files differed by their line ends - and, hours later, a second builder's reading found that this very check had run its commands against the working folder; both were mended before the freeze. Trial runs on the owner's own three boards found two sentences that were false and one wall in the easiest way of selecting parts.

And what it cost. Verdicts waited: by the records of the first three days a change said done waited a median of 22 minutes for its check and 175 minutes at the ninetieth percentile, almost half of that inside timed runs (the owner's count, swarm/OWNER_ORDERS.md). The timed runs took the PC for {{number:swarm.timed_run_hours}} hours in which almost nothing else finished. And the coordinator, told to use the whole workforce, cut two dozen new tasks in three hours where the order had meant finishing the ones that existed; the owner stopped it, eight of them were closed, and the rest of the work was shared out evenly instead.
