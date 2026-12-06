# knowledge/ - what pcbx knows, as data

| File | What it holds | Who reads it |
|---|---|---|
| `hard_rules.yaml` | Rules that are never violated. pcbx refuses to write a board that breaks a `gate` rule; `process` rules are built into the order of work. | engine (BUILDERs), gate and checks (CHECKER-V) |
| `preferences.yaml` | Net-class vocabulary, weights to compare layouts, distances, the calculation models (IPC-2152, IPC-2141, IPC-2221B spacing), the manufacturing profile. | engine; the frozen benchmark score does NOT read it |
| `recovery.yaml` | "If blocked by X, try A, then B, then C", with the cost of each step. | router and placer |
| `cases/` | Each past failure (or kept good example) and its fix, written as a test. | tests of all roles |
| `boards/` | Per-board knowledge of the owner's own boards (layer plan, protected copper, forbidden layers). | engine |
| `improvements.yaml` | The changes of the improvement loop that were KEPT (ids and overrides); read through `pcbx.improve`. | engine; written by the coordinator after a verdict |
| `loop_ideas.md` | Candidate hypotheses for the improvement loop that the workers met on the way, each with its numbers. Not rules: an idea becomes a change only as a loop task. | BUILDERs when they take a loop task |

Rules of the folder

- Only the coordinator edits these files. A worker asks in `swarm/inbox/COORDINATOR.md` and says which entry, which
  value and which source.
- Every entry cites its source: a file of the owner's notes as copied into `sources/` with the line number
  (`sources/FC/H743_FC/ROUTING_LESSONS.md:29`), a section of the task brief (`docs/TASK_BRIEF.md#method`), a
  datasheet in `docs/` or a standard with its table or figure. A number without a source carries the word ASSUMED.
- Hard rules with `origin: notes` are frozen: they may not be weakened or removed. A new hard rule needs a cited
  source (`origin: cited`).
- A lesson learnt during the work becomes an entry here or a case in `cases/` (self-improvement loop, step 5).

## Adding a rule

1. Decide what it is: something pcbx must never do (hard rule), something to weigh (preference), or a way out of a
   blocker (recovery step).
2. Add the entry with a new id (`HR-<GROUP>-<nn>`), the rule in one sentence that can be measured, `judged_on`,
   the numeric `params` with units, the `check` id of ACCEPTANCE.md section 6 that measures it, and the `source`.
3. Add a case in `cases/` that shows the rule working (a board or a small generated fixture, what must come out).
4. `python run_tests.py` - the knowledge tests check that every rule has an id, a source and valid check ids.

## Case files

`cases/case_<nnn>_<slug>.yaml`: `id`, `title`, `failure` (what went wrong), `fix`, `lesson`, `rules` (ids of hard
rules it belongs to), `source`, and `test`:

| field | meaning |
|---|---|
| `owner` | role that implements the test: COORDINATOR, BUILDER-A, BUILDER-B, BUILDER-C, CHECKER-V or CHECKER-B |
| `kind` | `unit` (pure function), `fixture` (small generated board), `board` (a board in `boards/`), `perf` (time limit), `process` (order of work seen in the run log), `static` (source inspection) |
| `target` | function or command under test, as named in `swarm/INTERFACES.md` |
| `given` / `expect` | input and the measurable result |
| `implemented_in` | the test file once it exists (`pcbx/tests/...`, `pcbx/checker/tests/...`, `tests/...`) |
| `status` | `todo`, `pass`, `fail`, or `n/a` with the reason - updated by the coordinator from the workers' reports |

A case whose expected numbers come from the notes is first reproduced on the owner's own board; a number that
cannot be reproduced is reported to the coordinator, never adjusted silently.
