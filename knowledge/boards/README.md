# knowledge/boards - what the owner already decided for a particular board

One file per board, named like the board file: `<stem>.yaml` (`H743_FC.yaml` for `H743_FC.kicad_pcb`). pcbx reads it
when no `<stem>.pcbx.yaml` lies beside the project itself; a file beside the project wins (the owner's overrides
always win: docs/TASK_BRIEF.md "The tool" item 3). Keys (all optional):

| key | meaning |
|---|---|
| `currents` | `{net: {amps, basis, source}}` - goes into currents.yaml with basis `user` |
| `voltages` | `{net: volts}` - for spacing |
| `classes` | `{net: class}` - forces the class of a net (one of the eleven) |
| `layer_plan` | `{layer: role}` - `signal`, `gnd_plane`, `power_regions`, `signal_no_fast`. It describes ONE stack: it applies only when its layers are exactly the copper layers of the board (the 6-layer Rev A checkpoints of the H743 share the stem `H743_FC` with the 8-layer Rev B the plan was written for); otherwise the plan is derived from the board and a note says so. In a `<stem>.pcbx.yaml` beside the project a plan that names a layer the board does not have is an error - the owner's own file has to fit his board |
| `placement` | board-specific distances that replace the defaults of preferences.yaml |
| `net_targets_mm` | soft length targets per net-name pattern (check E20) |
| `fixed` | references that must not be moved even when they are not locked in the file |
| `manufacturing` | `{profile: jlcpcb, via_in_pad: true|false|tabs, ...}` - `tabs`: a via of the pad's own net on a pad whose smaller side is at least 3.0 mm and that lies in its own pour (ACCEPTANCE_NOTES N-029; the numbers are the measure's, not this file's) |

Every value cites the note it comes from. Only the coordinator edits these files.
