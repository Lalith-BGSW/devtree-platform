# Review guide: pin-state files (default)

You are given a device-tree file that a Python generator produced from a pin-mux workbook, and the workbook rows behind it as markdown tables.
Check the file against the rows, line by line, and report a checklist.

## What to check
1. Every pin in a `pins = ...` line is a pin of a row in the "Rows used" table, and that row is for this peripheral.
2. The `function` matches the row's selected function / mux text.
3. `drive-strength` matches the row's drive text (a value such as x4 or 4mA means that number).
4. `bias` matches the row's pull text (pull-up, pull-down, none).
5. Output pins keep their direction comment; do not invent levels or directions the rows do not state.
6. Every row in the "Related rows left out" table has a reason that is plausible; if one clearly belongs in the file, propose adding its pin.

## Files with no `pins = ...` lines (controller or overlay files)
The rows given are the ones the generator matched to this peripheral by keyword, or the rows of the pins the sibling pin-state file defines.
Check names, modes and references in the file against those rows (for example a phy-mode or a controller instance named in the rows).
Do not invent values the rows do not give (PHY address, reset GPIO, regulator names): they stay as NEEDS REVIEW comments.

## Rules for edits
- Propose an edit only when a row clearly shows the file is wrong or incomplete.
- If the workbook cannot decide something, say so in the checklist as "unclear". Do not edit it.
- Use only pins that appear in the tables. Follow the file's own layout and names. Never invent values.
- Copy `old` / `anchor` exactly, one line of the file, occurring once.

## What Python checks in the file itself (machine-readable, editable)
```json
{"blocks": [
  {"label": "every mux block names a function", "block": "mux", "needs": ["pins", "function"]},
  {"label": "every config block sets drive-strength", "block": "config", "needs": ["pins", "drive-strength"]}
]}
```
