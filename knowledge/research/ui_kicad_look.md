# pcbx page - KiCad's own look (research for ROUND UI-3, order 53, 12-12)

Question: how should the pcbx page look so a KiCad user sees a KiCad tool, on one screen, without scrolling?

## What KiCad itself prescribes (dev-docs.kicad.org/en/rules-guidelines/ui/ - "User Interface Policy")
- Dialogs must not exceed 1024 x 768 at a 13-point font: our page must fit 1024 x 768 with NO page scroll.
- Header (title) capitalization for buttons and titles ("Run Again", "Make Order Files", "Open in KiCad");
  sentence capitalization for labels and messages ("Time limit", "U1 is in the schematic but not on the board").
- No trailing period on labels or buttons.
- At least 5 px padding between controls and the frame; layout by sizers (CSS flex/grid), never absolute sizes.
- Platform-default button order; OK/Apply semantics for anything that writes.

## The model to copy: KiCad 9's Design Rules Checker dialog (docs.kicad.org/9.0/en/pcbnew, dialog_drc_base.fbp)
- A notebook of tabs WITH COUNTS: Violations (n), Unconnected Items (n), Schematic Parity (n), Ignored Tests.
- Each tab: a tree list, one line per item with a severity icon (error / warning / exclusion).
- Bottom: filter checkboxes with numeric badges (All, Errors n, Warnings n, Exclusions n) and the buttons
  (Save..., Delete Marker, Delete All Markers) - the actions sit with the list, not scattered.
- Selecting an item centres the board view on it and highlights the object.
Also: Board Setup = a tree of pages on the left, the page on the right (for Tools and Values);
the Appearance panel = layers / objects with colour swatches and visibility toggles (for the pictures).

## Chosen
One screen (100 vh, the page never scrolls; long lists scroll inside their own pane): a toolbar row, a notebook of
tabs with counts, a status bar. Result = the DRC dialog pattern. Tools / Values = the Board Setup pattern.
Pictures = a viewer with an Appearance-like side panel. Theme = Windows' native look as KiCad shows it
(Segoe UI 9 pt, #F0F0F0 dialogs, white panes, 1 px borders, #0078D7 focus, list selection #CCE8FF) and its dark twin.

## Not chosen
Web-app cards, large rounded tiles, big headings, long single-column pages (what the reviewers had to scroll);
custom colour schemes that KiCad does not use.

Sources: https://dev-docs.kicad.org/en/rules-guidelines/ui/ ;
https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html (Design Rules Checker) ;
https://github.com/KiCad/kicad-source-mirror/blob/c81ed537/pcbnew/dialogs/dialog_drc_base.fbp
No code borrowed (layout ideas only).
