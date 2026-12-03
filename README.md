# PinMux → Device Tree Platform

Turns a PinMux Excel workbook into Linux Device Tree (`.dts`/`.dtsi`)
data. Everything that ends up in a DTS file is deterministic Python. An optional LLM (Bosch Model Farm) can EXPLAIN
the pins the tool refused to generate - it can never write or change any generated value. Two workflows:

1. **Generate from scratch** - build a DTS file in a reference file's
   style, from Excel data alone.
2. **Update existing reference files** - upload real DTS/DTSI files, patch
   only the values that disagree with current Excel data (leaving
   everything else byte-identical), save each under a new filename, and
   generate a "remainder" file for any Excel-defined pin not covered by
   any of the uploaded files.

## Verified status, scope and limits (read this first)

**Verified**
- Deterministic: every value comes from a workbook cell; no LLM generates or decides anything. The optional AI
  advisory is explanation-only and is tested to leave the generated DTS byte-identical.
- 15 backend test scripts and 35 USB-tool checks pass from a fresh extract, including a token-for-token
  reproduction of the accepted Suzuki Gerrit change and a real `dtc` syntax compile of the generated output
  for CCS20, POC_NESSY2, Honda and Suzuki (including the patched real pinmux files).
- Accounting: for every project tried (CCS20, POC_NESSY2, Honda, Suzuki, Iveco B1, A0_sample) each
  USB-matched pin lands in exactly one category - nothing is silently dropped.

**Not verified / not claimed**
- `dtc` here checks syntax and label consistency only (base-tree labels are stubbed). Nothing has been built
  against a real kernel tree, so device-tree *bindings* are unchecked.
- Consumer wiring (`&usbN` blocks, regulators) rests on two accepted/reference examples. With no existing DTS and
  no `--pattern`, both shapes are previewed in the combined view and neither is written to the output.
- Output levels (output-high/low) are never derived from Excel; they are left as NEEDS REVIEW.

**What generalises, and what was learned from one project.** Works across projects and SoCs of the same workbook family
(tested: CCS20, POC_NESSY2 = SA8155P; Honda, Suzuki = SA6155P; Iveco = SA7255P; TCC8050 fails closed). Pin classification, values,
verification, shared / boot-strap pins and the non-TLMM fail-closed rule do not depend on a project. Three things come from
the reference examples and are labelled so: (1) role names - the built-in keywords (OC, PWR_EN, VBUS) are the Gen5 naming seen so
far; a project that names them differently (Iveco: USB_FAULT_B, 5V0S_USB_EXTERNAL_EN) is taught with `--role SIGNAL=oc|vbus`
(or the "Signal roles" field) - until then those pins still get nodes, just not wired; (2) the `dwc3@a600000` / `usb2_phy0`
block is SA8155P-only (CCS20) and is emitted for no other SoC; (3) `qcom,default-mode-host` on usb0, 5 V regulators and the
output-level convention come from the two accepted examples (CCS20, Suzuki) - tagged as inferences, not read from the Excel.

**The general keyword generator ("Extract Pins by Signal")** follows the same fail-closed rule: a pin whose register is not a
`TLMM_GPIO_CFG...` one (SA7255P's SAIL pins) is listed in a NOT GENERATED comment and the review report, never emitted into
`&tlmm`. It also lists pins of the same Interface Group that the keyword missed (e.g. an IMU's chip-select when searching "spi") as
suggestions to confirm - never auto-included, because the same group also holds unrelated buses.

**What was removed from the USB side (it added noise, not output).** The quick-ask keyword box; the old `usb-consumer` endpoint, its models
and client code (the USB engine replaces them); the Extract panel's USB consumer section and its USB "Generate DTS" button; the
AI advisory in Hybrid mode (it stays in Explain mode); and the report sections that only said "none" - "Updated in existing file" with
no file, the "(none in file)" verification table, and empty unsupported-controller / cross-sheet-conflict headings. A section appears
only when it has something to say.

**What Hybrid mode assumes, and where that lives.** With no project file and no `--pattern`, Hybrid completes the output in the style of
the accepted example for the SAME SoC, from `backend/app/reference_templates.json` (SA8155P -> controller style, the CCS20 example;
SA6155P -> regulator style, the Suzuki change; any other SoC -> the default, reported as weaker evidence). To teach it a new accepted
example, edit that file - no code change. Output levels default to `convention` (a VBUS enable is OFF at boot, flagged; other output pins stay
NEEDS REVIEW); `excel` (the workbook's ResetValue, a register default that is "low" on almost every pin) and `none` are explicit choices in
Advanced options. The AI is called only when it has something to complete (facts, documents or a draft); with none it is skipped and the
report says so.

**Template-driven output files.** The USB output is written as separate files by role - `<project>_usb_pinmux.dtsi` (the `&tlmm`
pin states) and `<project>_usb_overlay.dts` (the `&usbN` consumers and regulators) - in the FORMAT of the templates you give
(`--template FILE`, repeatable; "Template DTS files" in Advanced options): indentation, `label: node` style, `mux{}`/`config{}` or flat
nodes, blank-line habits, line endings, the copyright header and `/dts-v1/; /plugin/;`. Only format is learned. No pin, label or
`#include` of a template is ever copied (the includes are listed in the report for a person to decide), and a restyled pin node is
parsed back and must mean exactly what the verified output meant - otherwise that file keeps the default format and says why. The
written files are verified again by the independent verifier, and they are made from the hybrid result only when it is clean. With
no template the files use the default (vendor BSP) format; with an existing DTS (`--dts`) that file is its own template.

**Format by Linux kernel version (no template available).** `--kernel 6.6` (field "Linux kernel version" in Advanced options) makes the
pin-state format follow that kernel. Measured on `sa8155p-adp.dts` of the mainline tree: v5.15 and v6.1 use nested
`label: label { mux { pins; function; } config {..} }`; v6.2 up to v6.12 use flat `label: label-name-state { pins; function; .. }`.
The tool fetches that tag's reference file (listed per SoC in `app/kernel_profiles.json`; `--kernel-reference PATH` names another;
`KERNEL_RAW_BASE` points at an internal mirror; the PowerShell/Windows-login route is used when the proxy asks for it) and learns only
its FORMAT - never its pins, labels, includes or copyright header. If the network is unreachable it uses the table of measured rules in
the same JSON file; for a version outside the measured range (5.15 - 6.12) it keeps the default format and says so - nothing is guessed.
A `--template` always wins. These are mainline conventions: a vendor BSP kernel (msm-5.4 and similar) can differ at the same version, so
the report says where the format came from. The overlay file has no kernel-version convention and keeps the template / default format.

**Vendor kernels and provenance.** A version number alone does not identify a vendor BSP's conventions. The report therefore always starts the
"Output files and format" section with `Format source:` - your template, a kernel reference (fetched), the built-in table, or the built-in
default ("NOT confirmed to match your BSP"). To follow a vendor tree, give `--kernel-base URL` (or env `KERNEL_RAW_BASE`, or the "Vendor kernel
tree" field): files are read as `URL/<tag>/<path>`. If a template and a kernel are both given, the template wins and the report says when its
layout differs from the kernel's. The only source that proves your project's format is an accepted file of your project (`--template`).
`scripts/run_all_tests.py` runs every test and prints PASSED / SKIPPED (customer sample not present) / FAILED.

**Result at a glance.** The card above the generated DTS is counted from the FINAL files (pin states, `&usbN` nodes, regulators, NEEDS REVIEW
lines, verifier result, format source, what the AI did) - never from an intermediate step. Its status is green only when nothing is left to
decide; otherwise it says how many decisions remain. The Python-only step's own counts sit in a collapsed detail. Every tab has a one-line
caption saying what it is.

The card also lists **the three parts of an accepted change** - 1. Regulators (`regulator-fixed`, root nodes), 2. Pin states (`&tlmm`), 3. USB
nodes (`&usbN`) - each with its count, the file it is in, a Copy button, and, when a part is absent, the reason (e.g. controller style has no
regulators because it wires oc-gpio / vbus-out-gpio on `&usbN` directly). In the overlay file the regulators come before the `&usbN` nodes.

**DTS Updater additions (merged from a second AI session).** The generic updater now keeps each file's own indentation, keeps a `default`/
`sleep`-state node unchanged (with a review note, since the workbook has no state-specific data), keeps an existing `function` when Excel only
gives an unverified candidate, shows per file how many pin states its format checker recognised, and - only if you tick the box and
`node_extractor` is on - lets the AI inspect unrecognised nodes as read-only advice. The template engine also understands
`pinmux{}/pinconf{}` layouts, TLMM controllers declared inside a SoC node, and comments inside nodes; a template with pin-state blocks it
cannot read is ignored (stated) rather than half-learned, and a fetched kernel file in an unfamiliar layout gives "unrecognized" instead of a guessed format.

Open items are split into **decisions** (a person must answer: a missing VBUS-enable pin, output levels, cross-sheet variants) and **for
information** (what was deliberately not generated and why: boot-strap pins, shared I2C pins, the hub IC node...). The card counts both;
the headline only counts decisions.

**Where the AI is used (and the ledger).** Six features can call the LLM: Explain flagged pins, Complete the DTS from facts /
documents / a draft, Suggest roles + audit missed pins, and Cross-check your workbook data for contradictions (all USB; ON by default; the data check runs on every Hybrid run and only reports - it never changes a value), plus Decode unknown cell values, Read unrecognised
DTS formats (generic; OFF unless listed in `LLM_FEATURES`, each falling back to its non-AI behaviour). Every USB
report with an AI mode on ends with "Where the AI was used in this run": each feature's switch, what happened, the gateway's real calls
and tokens, and the effect on the DTS (e.g. "0 lines of the final file differ from Python-only"). The AI never changes a verified line, so
that effect is usually nil by design - the table makes that visible instead of implied.

**Signal-name vocabulary (data, not code): `backend/app/usb_role_keywords.json`.** The words that make a signal an over-current
pin (`OC`, `FAULT`, `OVERCURRENT`, ...) or a VBUS / port power enable (`PWR_EN`, `VBUS`, `EXTERNAL_EN`, ...), as regular expressions
matched against the part of the Gen5 Signal Name after the colon. Edit the file to teach a project's naming - no code change, no new
pack. A signal that matches neither stays an "other GPIO"; in Hybrid mode the AI is then asked about it. The verifier reads the same
file. Whatever matches is still checked against the workbook's direction (over-current = input, VBUS enable = output). When the NAME and
the DIRECTION contradict each other (e.g. `EXTERNAL_EN` listed as an input), neither the AI nor Python can tell which is wrong, so it
is a CONFLICT for a person: stated in the report, in the open items and as a `NEEDS REVIEW` on the pin itself, and in the AI
suggestions a separate "I know the board: use it anyway" button - never a silent rejection and never an automatic acceptance.

**AI suggestions (Hybrid mode, `--ai-suggest`) - for what Python cannot decide, always confirmed by a person.**
(1) *Signal roles*: a signal that is really an over-current pin or a VBUS enable but is named in a way Python does not know
(e.g. `USB_FAULT_B`) is generated yet not wired. When its controller instance still lacks that role, the AI proposes `oc | vbus | other`
with a quote of the signal name. (2) *Missed pins*: Python lists USB-looking pads and supplies that were not matched (no pinctrl impact)
and asks the AI about the few unmatched GPIOs that mention USB. Python validates every answer - the pin is one it sent, the quote occurs
literally in the workbook text, a role fits the workbook's own direction (over-current = input, VBUS enable = output), and one controller
slot is never given to two pins - and nothing is applied: an accepted suggestion becomes a button (`--role SIGNAL=oc`,
`--include-pin GPIO_N`) and Python then writes every value from the Excel. A role you set yourself is checked against the direction too
(a warning, never a block). Needs `usb_suggest` in `LLM_FEATURES` (it is in the default).

**How "works in all cases" is checked.** `backend/scripts/usb_cases_test.py` runs EVERY project of every workbook available
(samples/, plus any listed in `USB_CASE_WORKBOOKS`) through the same pipeline with an AI that misbehaves on purpose - an invented
regulator inside `&tlmm`, an unfilled `FACT <n>` placeholder, an invented hub with a compatible string and an address, a node with no
checkable specifics - and asserts invariants that name no pin, project or SoC: every matched pin is accounted for; no pin number
appears that is not the project's own; Python's output is never changed; every Python state survives; nothing the AI invented stays
active; a "pattern assumed" banner appears only when the template really added content; the final file compiles. A new project is
just another row.

**Scope**
- USB only, and only Qualcomm TLMM pins (`TLMM_GPIO_CFG...`). Pins on another controller (e.g. SA7255P `SAIL_CFG`)
  or on a workbook with no register-setting data (e.g. TCC8050) are listed with their Excel values and NOT emitted.
- Of the pins matched for USB, only single-purpose TLMM GPIOs become nodes. Shared pins (e.g. CCS20 `GPIO_92`,
  `GPIO_23/24`), boot-strap pins and PHY/supply pads are listed in the report with the reason - by design.
- Hub / no-hub: pins are split into "with hub" / "without hub" by the word HUB in the workbook's own signal or
  interface-group text. Hardware-variant wiring is only reported (a USB-named sheet that disagrees with the
  Database sheet - seen in 1 of the 4 workbooks tried); the tool does not choose a variant for you.

**Before you share this outside the team**
`backend/samples/` contains real customer workbooks and DTS files (Nissan, Honda/Suzuki). The tests need them;
remove or replace them before the project leaves the team.

## Status

Built and verified end-to-end against the real files for this project
(`Nissan_CCS20_SA8155PSIP_PinMux.xlsx` and
`sa8155p-oem-aivi2-ccs20-common-pinmux.dtsi`) - not just synthetic data.
Every claim below has a corresponding test script or was confirmed via
live `curl` calls against a running server.

### The big architectural decision: hardcoded schema, not guessed

Early versions dynamically detected the workbook's structure (which
columns belong to the SoC vs. which project) via keyword heuristics. Real
testing showed this could miscount columns with no way to catch itself.
Since every workbook of this type has an identical, confirmed-fixed
structure, the schema is now hardcoded (`app/schema.py`) - all 124 real
columns, verified byte-for-byte against the actual file. Upload now
*validates* against this known schema (and clearly flags a mismatch)
rather than guessing. No more manual classification step.

### Real bugs found and fixed along the way

Each of these only surfaced from testing against the actual real files,
not synthetic data - listed here because they're the kind of thing that
would silently produce wrong output if reintroduced:

- **Pin identifier**: `ID (SA8155P)` is a row-counter, not a pin name -
  excluded from identifier candidates; ball name/ID matching now handles
  the workbook's multiple chip-revision variants (SA8155SIP/SA8195SIP/
  SA8155SoC/SiPV1/PRE-SiPV2).
- **63.5% of rows aren't real signal pins.** `NC`/`AGND`/`DNC`/`VDD*`
  rail labels are deliberately-populated non-signal markers, not blank
  data - excluded from DTS generation (`app/constants.py`).
- **Duplicate-pin validation used the wrong key.** `PinMuxed Name` like
  `AGND` intentionally repeats on hundreds of different physical balls -
  validation now keys on the physical ball ID instead.
- **Search matched theoretical capability lists**, not actual pin
  assignment - e.g. "bluetooth uart" pulled in SPI/audio/Ethernet rows
  because the SoC's `Interfaces` capability field mentioned "UART" among
  a dozen options. Search now scopes to fields that reflect real
  assignment only.
- **RAG silently truncated results** even after keyword filtering had
  already narrowed them - fixed so filtered queries do a full scan of
  every row in the project, not a fixed top-k slice.
- **Real `Direction` values are `"0: IN"`/`"1: OUT"`**, not plain
  `"in"`/`"out"` - the DTS generator's direction-bucketing (which splits
  UART TX/RTS from RX/CTS into separate nodes, matching the real
  reference file's pattern) initially missed this and merged everything
  into one node.
- **Malformed DTS output** (`function = "gpio"` for PCIe/SD/TDM pins) -
  fixed to always derive the function name from the workbook's own
  interface value, never a hardcoded fallback, regardless of whether a
  reference file happened to contain a matching example.

## Architecture

```
PinMux Workbook (.xlsm/.xlsx)
        |
Workbook Parser          (openpyxl; reads visible + hidden columns;
        |                 validates against the hardcoded schema)
        |
Normalizer                (per-project NormalizedRecords: SoC + project
        |                  fields merged; legend/lookup rows filtered)
        |
RAG Index                  (lexical by default, zero dependencies; upgrades
        |                   automatically to embeddings if numpy +
        |                   sentence-transformers happen to be installed)
        |
Validation Engine            (duplicate pins, missing interface, UART
        |                     completeness, mandatory fields)
        |
   +----+----+
   |         |
Generate   Update existing reference files
(from      (parse -> match pins to Excel -> patch only what
 scratch)   disagrees -> remainder file for uncovered pins)
   |         |
   +----+----+
        |
.dts / .dtsi output, matching the real reference file's structural
style (&tlmm { label: label { mux{}; config{}; }; }; ...)
```

The optional LLM layer (`app/llm_client.py`, `app/usb_ai_advisor.py`) sits beside this pipeline, never inside it:
the files that produce DTS text (`app/generators/*`, `tool/usb_dts_tool.py`) take no input from it. See
"AI advisory" below.

## Project layout

```
backend/
  app/                          the engine (shared by the web app, the CLI and the Copilot agent)
    main.py                      FastAPI app - HTTP endpoints, incl. /api/workbook/{id}/usb-tool/*
    models.py, store.py          schemas; in-memory sessions (recovered from data/uploads after a restart)
    schema.py, schema_registry.py  hardcoded SA8155P schema + confirmed-schema registry (data/confirmed_schemas.json)
    parsers/                     workbook_parser, normalizer, dts_parser (existing .dts -> editable nodes)
    generators/                  dts_generator (from scratch), dts_updater (patch existing files)
    usb_consumer_generator.py    USB pin categorization (oc/vbus/other/PHY/unsupported controller/needs review)
    peripheral_extractor.py, md_exporter.py, review_report.py, validators/, rag/, templates/
    llm_client.py                Bosch Model Farm client (stdlib only); inert until a key is configured
    usb_ai_advisor.py            explains flagged pins; its answers are checked against the workbook evidence
    ai_value_decoder.py, parsers/ai_node_extractor.py   older opt-in LLM helpers (off by default)
  tool/
    usb_dts_tool.py              the USB engine: check / update / generate  (CLI + run(args))
    verify_dts.py                independent checker for ANY DTS against the workbook
    test_usb_dts_tool.py         35 end-to-end checks incl. a real `dtc` compile (skipped if dtc is absent)
  scripts/                       22 backend test scripts (incl. LLM client + advisor tests against a local mock
                                 gateway) + the synthetic-workbook generator
  samples/                       real workbooks + DTS files the tests run against (see "Before you share this")
frontend/src/components/         UploadPanel, AnalysisPanel, Workspace, DtsUpdatePanel,
                                 PeripheralExtractPanel, UsbToolPanel, BgaGrid
.github/agents/                  Copilot agent that runs tool/usb_dts_tool.py (never writes DTS itself)
```

## Running it locally

**Backend**
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # no configuration needed - see .env.example
uvicorn app.main:app --reload --port 8000
```

Windows (PowerShell):
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   REM no configuration needed
uvicorn app.main:app --reload --port 8000
```

`requirements.txt` only lists dependencies with prebuilt wheels
everywhere - no C/C++ compiler needed. RAG search is pure-Python lexical
matching by default; uncomment the `numpy`/`sentence-transformers` lines
at the bottom for embedding-based search (optional, skippable).

**Frontend**
```bash
cd frontend
npm install
npm run dev              # http://localhost:5173, proxies /api to :8000
```

## Windows package

Build a folder-based EXE and ZIP from the project root:

```powershell
.\packaging\windows\build.ps1
```

The build includes the compiled frontend, Python runtime, application templates
and profiles. It runs a synthetic-workbook smoke test against the actual EXE
before creating `dist/windows/DevtreePlatform-windows.zip`. Real credentials,
customer workbooks and uploads are not bundled. Recipients extract the entire
ZIP and run `DevtreePlatform.exe`; Python and Node.js are not required.
User data is stored in `%LOCALAPPDATA%\DevtreePlatform`.
See [Windows packaging instructions](packaging/windows/README.md) for setup,
optional AI, logs, shutdown, external tools and clean-machine release checks.

## AI advisory (optional)

**What it does.** For the pins the tool deliberately did NOT generate (shared pins, boot-strap pins, pins on an
unsupported/unconfirmed controller) it asks the model to explain the situation in plain language and list what
the hardware owner must confirm. The result is a separate report section ("AI advisory - explanation only").

**What it cannot do.** It cannot change the DTS: the output is byte-identical with and without it (tested, also
through the web API). Its answers are untrusted input: every quoted piece of evidence must literally occur in
the evidence that was sent, and any specific it adds that is not in that evidence - an I2C address, a
`vendor,model` compatible string, output-high/low, a GPIO flag - is removed and counted in the report.

**Hybrid mode: Python -> AI -> Python (the recommended AI mode).** Each does what it is best at, and the result is ONE
final file:
1. *Python* extracts the workbook, classifies every USB pin, and generates the verified nodes (values straight from Excel).
2. *AI, first reading:* it can read documents you supply (datasheet notes, schematic text, a change description; `.txt`/`.md`)
   and extract facts, each with a verbatim quote. *Python* keeps a fact only if its quote literally occurs in the document and
   every specific in the fact (address, compatible, level) is inside that quote.
1b. *Python, template completion:* with no reference file and no chosen pattern, hybrid mode completes the output with the
   ACCEPTED-CHANGE template (the Suzuki change: regulator-fixed VBUS regulators, `&usbN` consumers, output levels by its
   "regulator off at boot" convention) by running the same tool with `--pattern regulator` internally. The Python-only
   output is not changed, every assumed line is tagged, and the report starts with a PATTERN ASSUMED banner. Choosing a
   pattern yourself, or attaching the project's DTS, always wins over the template.
   If the AI is unavailable, this Python completion and your level facts are still delivered.
2b. *Python again, for the simple facts:* a fact that names one pin and states its boot level ("gpio82 boots output-low")
   is applied by Python itself - a mechanical edit, not something to trust a model with (one ignored it in a real run).
   "Reset is active low" is never read as a level. Every fact you give is then accounted for in the report: applied by
   Python / used by the AI / NOT used (with what is usually missing, e.g. the I2C controller label) / NOT applied.
3. *AI, then writing:* it completes what the workbook cannot state - from the verified nodes, the flagged pins' evidence, the
   accepted document facts and any facts you typed. It can also CORRECT a draft you give it (Copilot's, a colleague's).
4. *Python again:* the existing verifier checks every line against the Excel and sends exact findings back for repair (max 2
   rounds); verified lines the AI changed or dropped are caught; `dtc` must compile it.
5. *Python demotes the rest:* any AI-added line whose I2C address, compatible string, output level, GPIO flag/number or
   base-tree label is in none of the verified output / evidence / facts becomes a `// UNVERIFIED` comment (a whole node if the
   flagged line opens one) and is listed. The merged file is verified and compiled again.
An output level is only accepted for the pin a fact names (a fact for gpio82 does not license gpio113); an unbacked level is
demoted and the NEEDS REVIEW marker is put back. The result is also rendered as a **Hybrid Combined View** (`<combined>.hybrid.dts`):
changed nodes replaced in place and tagged, anything the AI added in a separate "4. AI-ADDED AND VERIFIED" section - the Python
Combined View itself is never edited.
The final file (`<out>.hybrid.dtsi`; "Hybrid final output" in the UI) therefore has only two kinds of active lines: Python-generated
and AI-added-and-verified. Python's own output (`--out`) is never changed. CLI: `--ai-propose`, `--facts`, `--docs`, `--ai-draft`;
web: AI assistance -> "Hybrid". "Nothing omitted, nothing wrong" means exactly this: every pin is accounted for, every value is from the Excel, the template or
a fact you gave, and everything the output cannot state is in a "Still needs a decision" list with the one action that
resolves it (e.g. CCS20's usb1 VBUS: the candidate pin, its schematic net, and `--vbus-pin`). It does not mean every value
is known - output levels and the BSP's wiring style are not in the Excel.
What the AI cannot do: know hardware facts nobody gave it - those stay NEEDS REVIEW. Tested against
a mock gateway, including that disabling demotion, the source guard, or the document-quote check makes the tests fail.

**Data sent.** Per flagged pin: signal names, mux options, interface group, the imported schematic net trace and
the Excel remark. No workbook rows, no DTS text. For hybrid mode it also sends this run's USB nodes, your facts/draft, and the text of any documents you supply. Other features (`chat`, `value_decoder`, `node_extractor`) send
more and stay OFF unless you add them to `LLM_FEATURES`.

**Set up** (Bosch Model Farm). Copy `backend/.env.example` to `backend/.env` (gitignored - never commit or share the
real key) and set at least `LLM_API_KEY` and `LLM_DEPLOYMENT`. Then, on your network:

    cd backend
    python -m app.llm_client check        # one tiny call; prints the exact problem if the path/key/proxy is wrong

Use it: CLI `--ai-advice`, or the checkbox in the web panel (disabled until configured). Restart the backend after
editing `.env`.

**Verified here / not verified here.** The request shape follows the Model Farm reference and is tested against a
local mock gateway (path, api-version, both auth headers, GPT-5 parameters, 401/403/404/429, unreachable host, key
never in an error). It has NOT been run against the real gateway from the development environment - `check` is that
test.

## Using the "update reference files" workflow

1. Upload and build the workbook as usual.
2. In the workspace, use the **Update Reference DTS Files** panel: drag
   in one or more existing `.dts`/`.dtsi` files.
3. Each file gets an editable output filename (defaults to the original
   name - change it before running if you want).
4. Click **Update** - the app parses each file, matches its pins against
   current Excel data, and patches only the values that actually differ
   (with an inline `/* UPDATED from Excel: field 'old' -> 'new' */`
   comment). Nodes with no Excel match, or that don't match the
   recognized shape at all, are left completely untouched.
5. Download each updated file under its chosen name, plus a **remainder**
   file covering every Excel-defined signal pin that didn't appear in any
   of the uploaded files.

This is deliberately conservative: a node is only edited when its pins
cleanly match Excel data; anything ambiguous is left alone rather than
risk corrupting a real reference file. `dts_update_test.py` exercises
this against exact-match, partial-match, no-match, and
parser-doesn't-recognize-this-shape cases.

## Calibrating to your real workbook

Since the schema is hardcoded now, most of the earlier "does this
generalize" uncertainty is resolved - confirmed via `schema_test.py`
built directly from `app/schema.py`'s column definitions, and via live
testing against the real file. Remaining open items:

1. **Shadow/backup fields** (`PinMuxSHDW0`, `SelectedSHDW`) aren't used
   by the normalizer or generator - semantics unconfirmed without seeing
   real values in those specific columns.
2. **Sleep/idle DTS states** - the real reference file shows some pins
   have both an `_active` and `_sleep` configuration (same pins, muxed
   differently for low-power). The workbook has no distinct "sleep
   config" column, so only the primary/active state is generated -
   documented gap, not silently dropped.
3. **Compare projects / impact analysis** (original spec's "Future
   Enhancements") - not built. The data model supports it (both projects
   normalized and queryable) but there's no dedicated endpoint/UI.

## The USB engine - one tested implementation, three ways in

USB got dedicated, hardened treatment beyond the general schema-driven
pipeline above: per-project VBUS/OC convention detection (never
defaults - stops and asks if it can't tell), minimal in-place patching
of existing pinctrl nodes, cross-sheet consistency checks (a
USB-named sheet like `USBHUB` disagreeing with the `Database` sheet
about which GPIO does what), and a companion verifier that checks
*any* DTS - yours, a colleague's, an AI's - against the workbook,
keeping WRONG / AMBIGUOUS / UNVERIFIABLE strictly apart.

This logic lives in exactly one place, `backend/tool/usb_dts_tool.py`
and `backend/tool/verify_dts.py`, each structured as a `run(args)`
function callable directly (not just via `argparse`). Three interfaces
call that same function - none of them reimplement any of the logic:

1. **CLI** - `python backend/tool/usb_dts_tool.py --excel <wb> --project
   <NAME> --dts <existing.dtsi> --out result.dtsi --report report.md`
   (see `backend/tool/README.md` for the full flag reference: `--pattern`,
   `--vbus-pin`, `--resolve`, `--overlay`/`--insert-after`, `--combined`,
   `--inventory`). `verify_dts.py` takes the same `--excel`/`--project`
   plus `--dts <file-to-check>` and optional `--existing <project-file>`
   for duplicate-definition detection.
2. **Web UI / API** - a "USB DTS Tool" panel in the same Workspace screen
   as every other feature, reusing the workbook you already uploaded (no
   second upload of the Excel file - only an existing DTS/overlay to
   check-or-update is a fresh upload, since those were never part of the
   workbook upload to begin with). Backed by
   `GET /api/workbook/{workbook_id}/usb-tool/projects`,
   `POST /api/workbook/{workbook_id}/usb-tool/update-or-generate`,
   `POST /api/workbook/{workbook_id}/usb-tool/verify` - JSON responses
   with the same `out_text`/`report_text`/`summary` fields the CLI
   prints. Because the workbook's file path is stable for the session
   (not a fresh temp file per call), the parsed-workbook cache works
   here too - a second run against the same session is fast.
3. **Copilot agent** - `.github/agents/universal-usb-dts-generator.agent.md`
   runs the CLI form and reports its output; it's instructed never to
   write DTS by hand and to stop (not improvise) if the engine files
   are missing from the workspace.

Real workbooks (`Nissan_CCS20_SA8155PSIP_PinMux.xlsx`,
`Honda_database_v2.xlsx`) and their real project DTS files live in
`backend/samples/` for trying any of the three paths immediately.
`python backend/tool/test_usb_dts_tool.py` runs 21 checks against
that real data, including a token-by-token reproduction of an actually
accepted Gerrit change - not synthetic fixtures.

**Known limitation:** the "Check a DTS" panel only checks against the
project's own USB pins by default; the CLI's `--all-pins`/`--existing`
flags (checking every pin, or flagging duplicate definitions against
other real project files) aren't yet exposed in the UI - use the CLI
directly for those two cases.

## What's deliberately simple (v1 scope)

- **In-memory store** (`app/store.py`) - one process. After a restart a session is rebuilt from the
  saved workbook when its schema is known; swap for Redis/Postgres if you need more.
- **RAG index** - flat in-memory search per project. Fine at real-file
  scale (a few thousand rows); swap for FAISS/Chroma if that changes.
- **DTS node-type recognition** covers uart/i2c/spi/gpio explicitly, plus
  a data-driven fallback (function name derived from the workbook's own
  interface value) for everything else - PCIe/SD/TDM/audio pins generate
  correctly-named but not deeply-modeled nodes.

## Generic generator (full pinmux draft) - how it writes nodes

Python only; the AI never writes a line. It is a starting point for a new project - the everyday jobs are **Update an existing DTS** and **Check an existing DTS** (both are at the top of the page).

- **One node per signal.** A plain GPIO (reset, enable, interrupt) gets its own node named after its Gen5 signal (`CPU_USBHUB_CTRL_1V8:RST` -> `cpu_usbhub_ctrl_rst`; a boot-strap `BOOTCFG` name is never preferred).
- **Pins share a node only when every setting matches** (function, drive strength, bias, direction). A bus (QUP / TDM / PCIe ...) keeps its pins together only while they match. `render_node` refuses a node whose pins differ, so a first-pin value can never be applied to the rest.
- **Output levels are never guessed.** The Excel says OUT, not high or low; the node carries `NEEDS REVIEW: output pin ...` until a person states the level. The updater keeps an existing `output-high` / `output-low`.
- **Pads that are not TLMM pins are not written into `&tlmm`** (DSI, CSI, USB PHY, UFS, DP, JTAG, PCIe lanes, SSC ...). They are listed in a comment. Judged only when the workbook gives its GPIO pins `TLMM_GPIO_CFG` registers.
- Checked by `scripts/generator_values_test.py` (synthetic records, plus the Honda workbook when present: every GPIO compared with its own workbook values).


## Test kit (no real data needed)

`test_kit/` has a fabricated demo workbook, template and existing-DTS samples and `run_checks.py`, which exercises every option and checks the result against known answers. See `test_kit/GUIDE.md`.

## Ethernet (RGMII / RMII / MDIO / EMAC / SGMII)

Tab **Generate Ethernet files**, or `python backend/tool/eth_dts_tool.py --excel board.xlsx --project CCS20 --kernel 6.6 --out-dir out/`.

- A pin is Ethernet only when the workbook's **selected** function says so (`selected_interface` / `pinmuxed_name`). The `interfaces` capability list is never used.
- Filters: RGMII, RMII/MII, MDIO/MDC, EMAC, SGMII (SGMII is SerDes: a note, never a pin state). CLI: `--family rgmii --family mdio ...`.
- Selection uses the **Selected Interface** cell alone. Names, remarks and capability columns never add a pin. A pin you want anyway (PHY reset, interrupt) can be added with `--include-pin GPIO_N` (muxed as gpio).
- Function names come from `backend/app/eth_profiles.json` (SA8155P table read from Linux v6.6 `pinctrl-sm8150.c`). The workbook's mux value is compared with it; a disagreement is marked NEEDS REVIEW. Another SoC: add an entry to that file; without one only RGMII/RMII are generated, marked for review.
- Output: `<project>_ethernet_pinmux.dtsi` and `<project>_ethernet_overlay.dts` (`&ethernet` with `pinctrl-0`), in your template's format, else the kernel's (`--kernel`), else the default. phy-mode, PHY address, PHY reset and PHY-vs-switch are never guessed: they are NEEDS REVIEW.
- The finished files are read again by an independent checker (`eth_generator.verify_text`). AI (optional): a data check only; it never writes into the files.
- Test: `python backend/scripts/eth_generator_test.py`.

### Before using Ethernet on a new workbook: discover how it writes Ethernet

Workbooks differ per project and SoC. Run the read-only scan first:

`python backend/tool/eth_discover.py --excel board.xlsx --out eth_discovery.md`

It lists every column that contains an Ethernet word (with samples and whether the column looks like a capability list), each Ethernet row with its key cells, and what the current rules would do with it. Use it to see which column holds the real selected function in that workbook.

Verified on real workbooks (Nissan CCS20 / POC_NESSY2, Iveco CDC, Honda GenID, Suzuki DAX): only the Nissan projects select Ethernet on TLMM pins (RGMII on 12-13 pins; the workbook's mux values match the SA8155P pin table on all of them). In the other workbooks Ethernet appears only as an alternate function (Interfaces / PortN columns), as SGMII SerDes lanes, or on SAIL pins, so the tool correctly reports "no Ethernet pin is selected". The selected function's mux value is `regsetting<N>` where N is the 'PinMux Setting' cell.


### Ethernet: board-wired control lines (second rule)
Rule 1 is unchanged: a pin is Ethernet when its **Selected Interface** says so. Rule 2 adds the PHY's own control lines that the workbook sets as
`GPIO` / `WUP_GPIO` but the board wires to Ethernet: its **Gen5 signal** carries the word ETH
(e.g. group `CPU_ETH`, signal `CPU_ETH_CTRL_1V8:MDIO` / `:RST_B` / `:INT_B`). They are generated as `gpio` pin states, marked "board-wired control line",
with drive/bias from the workbook. A group-only or signal-only match (e.g. a USB "PHY" pin) is not enough. Turn it off with `--no-board-wiring`.
Real workbooks: Nissan POC_NESSY2 gains MDIO (gpio59), reset (gpio79) and interrupt (gpio124). Iveco B1/B2 have only SGMII0 SerDes lanes (no pinctrl).

### Ethernet: all evidence, and how the AI helps (third rule)
Python weighs every column, but only two kinds of evidence create a pin state: **Selected Interface** says Ethernet (rule 1), or the **Gen5 signal**
carries ETH on a pin set as GPIO / WUP_GPIO (rule 2). Everything else is only **suggested** in "Left out", with the column and value as evidence and an **Add** button:
- `likely` = Interface Group says ETH, or two live columns mention Ethernet, no note says "not in use", and Gen5 does not name another function;
- `possible` = everything else (one mention, an old-import column `old_*`/`cmp_*`, a "not in use" note, or a Gen5 name for another function).
Power-rail names (`PWR:..._ETH`) and the capability columns (`Interfaces`, `PortN`, `InstanceN`) are ignored. Pins with no TLMM number (e.g. SAIL) are only counted in a note.

With **AI data check** on (`--ai-check`) one extra call (`app/eth_ai.py`) reads each suggested pin's own cells and says `ethernet_gpio` / `not_ethernet` / `unclear`
with a role (mdio, mdc, reset, interrupt ...) and a verbatim quote, and quotes **board facts written in words** (phy-mode, clock delay, PHY address, reset, link
partner, speed). Python verifies every quote, drops a fact whose value is not inside its quote, and caps the AI at `unclear` when a note says "not in use / spare /
reserved". The AI never changes a file: you press Add, and Python generates the pin from the Excel. Test: `scripts/eth_ai_test.py`.

## SPI (master / slave)

`python backend/tool/spi_dts_tool.py --excel board.xlsx --project CCS20 --kernel 6.6 --out-dir out/` (also the **Generate SPI files** tab).

- **Which pins:** only those whose *Selected Interface* is SPI (`SPI-M_QUPn[_SEk]` = master, `SPI-S_QUPn` = slave). The `Interfaces`, `PortN`, `InstanceN` and `RegSetting` columns list what a ball *could* do and are never used to pick pins. Pin role (MISO / MOSI / SCLK / CS0..n) comes from the pin's own name, then the Gen5 signal tail.
- **Function name:** from the SoC pin table in `backend/app/spi_profiles.json` (read from the Linux pinctrl driver): `qupN` for the selected QUP, or the `qup_lK` function the workbook's own mux value points at (native chip selects 1..n often sit on `qup_l*`; flagged for confirmation). The workbook mux value is `PinMux Setting = Qk` -> `RegSettingQUPk = TLMM_GPIO_CFGn(5:2)=v`; a disagreement with the table is written as NEEDS REVIEW, never resolved silently. A SoC without a table gets the workbook's QUP name as function, every pin marked for review.
- **Verified tables:** SA8155P / SM8150 only. SA6155P and SA7255P have no table yet (function names `qupN` / `qupN_seK` are the workbook's, marked for review) - add them to `spi_profiles.json` from the SoC's `pinctrl-*.c`.
- **Consumers:** one `&spiN` per QUP (`status`, `pinctrl-0` with that engine's pins; `spi-slave` for slave engines) and the `&qupv3_id_X` wrapper to enable. SPI devices (compatible, chip select, frequency, mode) are not in the pin data and stay as review comments.
- **Board-wired control lines:** a pin whose Gen5 signal says SPI (`..._SPI_...:SPI_M_REQ`, a software chip select) but whose Selected Interface is `GPIO` / `WUP_GPIO` is generated as a `gpio` pin state ("wired") and put in the controller of the same Gen5 group and mode (`SPI_S_` -> slave, `SPI_M_` -> master). With no match it stays unassigned and is listed as a decision. `--no-board-wiring` switches this off.
- **Direction:** a Direction cell that contradicts the role (e.g. master SCLK = IN) is reported as a review note; function pins do not use Direction.
- **Not TLMM:** other pin controllers (e.g. Telechips GPSB on TCC8050) have no GPIO number in the data: a note, no pin state.
- **Check:** an independent reader re-parses the finished files against the workbook and the table (function on that pin, one engine per controller, every selected pin present, drive / bias). The optional AI data check reads each pin's cells for contradictions and never changes the files.
- **Not covered yet:** grouped (rx/tx) and multi-state (default/sleep) formats, same as USB / Ethernet; `dtc` has never been run on the output.

SPI also cross-checks the **Gen5 signal** against **Selected Interface**: a pin selected as SPI whose Gen5 signal names another bus (UART, I2C, CAN ...) is still generated from Selected Interface but flagged NEEDS REVIEW; a pin whose Gen5 signal says SPI while a non-GPIO, non-SPI function is selected is not generated and appears under "Left out" with the reason. On the four sample workbooks the two columns agree.

### SPI: AI (optional, suggestions only)

`--ai-check` / the AI switch on the SPI tab does two things, neither writes into the files: (1) the data check of the generated pins (contradicting remarks, Direction vs role); (2) `backend/app/spi_ai.py` reads the **Left out** candidates (pins not selected as SPI that carry SPI wording in another live column, e.g. a software chip select or a REQ line) and answers `spi_line` / `not_spi` / `unclear` with a verbatim quote, and quotes board facts written in words (SPI mode, max frequency, device, chip select) for the `&spiN` device nodes. Python rejects any quote not in the cells, any fact value not inside its quote, any verdict capped by a "not in use / spare" note or by a Gen5 signal that names another bus; the Add button turns an accepted candidate into `include_pins`, generated from the Excel. Candidate tiers: "likely" only when the Interface Group says SPI (or Gen5 is empty and two live columns agree); wording like "could be used as SPI" and capability columns are ignored; reference-only wording is "possible".

Tests never use your real gateway: `scripts/run_all_tests.py` removes LLM_* / FARM_* / proxy variables from the test processes and sets `PINMUX_NO_DOTENV=1`, so a filled-in `backend/.env` cannot make the mock-gateway tests fail (HTTP 403 from the real gateway). To run a single test script by hand with a real `.env` present, set `PINMUX_NO_DOTENV=1` first.

SPI board-wired lines: when no selected pin shares the line's exact Gen5 group, it is tied to the engine whose Gen5 groups start with the same two name parts (e.g. `CPU_SBR_...`) if that points at exactly one engine; the pin state then carries a NEEDS REVIEW note. Two or more candidate engines: not guessed, listed as a decision.

## Combined DTS (USB + Ethernet + SPI + UART + I2C)

One pin-state file (`<project>_all_pinmux.dtsi`, a single `&tlmm` with a section per peripheral) and one consumer file (`<project>_all_overlay.dts`) for everything generated so far.
Each peripheral is produced and verified by its own engine; `app/combined_dts.py` then merges the parts and cross-checks them: the same GPIO in two peripherals, the same label or controller node defined twice, and `pinctrl-N` references that do not resolve. Conflicts are reported, never resolved silently.

- UI: "Combined DTS (all)" task. API: `POST /api/workbook/{id}/combined/generate`.
- CLI: `python tool/combined_dts_tool.py <workbook> --project NAME --peripheral usb --peripheral ethernet --peripheral spi --kernel 6.6 --out-dir out`
- Test: `python scripts/combined_dts_test.py`

### Decisions, assumptions and what is left out (combined output)

The combined files no longer only flag open items; where the workbook gives evidence the value is written and the source is quoted:

- `decided:` - taken from the workbook or a fixed rule (SGMII selected -> `phy-mode = "sgmii"`; a QUP function pin's Direction cell that contradicts its SPI role -> the role wins; a mux value that disagrees with the SoC pin table -> the table is used). The workbook cell to fix is listed.
- `NEEDS REVIEW (evidence: ...)` - an output pin's level from the live ResetValue column; the `irq = INT` flag marks an interrupt line.
- `NEEDS REVIEW (assumed default)` - `phy-mode = "rgmii-id"` for RGMII, and the USB controller-node style when nothing in the supplied files confirms a style (use `--usb-pattern regulator` if your BSP differs).
- Values with no evidence anywhere (PHY address, PHY reset GPIO, SPI devices, USB output levels without a ResetValue) are not invented; they stay visible as NEEDS REVIEW / open decisions.
- An SGMII-only project (SerDes lanes, no TLMM pins) gets an `&ethernet` node and no pin states.
- The combined report lists every open decision and every pin left out (with the reason); the pin-state file ends with a comment block of the pins left out for a stated reason.

Not decided by the tool: the `spi-slave` / `spi-target` property name (the kernel version at which it changed has not been measured, so it stays a NEEDS REVIEW line).

## UART

`app/uart_generator.py` (profile `app/uart_profiles.json`, tool `tool/uart_dts_tool.py`, tab "Generate UART files", API `POST /api/workbook/{id}/uart-tool/generate`) works like the SPI engine.

- **Which pins:** only those whose Selected Interface says UART: `UART_QUPn` (2-wire) and `HSUART_QUPn` (with CTS/RTS), also `..._QUPn_SEk` on newer SoCs. The `Interfaces` capability list is never used.
- **Role (tx / rx / cts / rts)** comes from the pin's own PinMuxed Name (`UART_Tx`, `HSUART_CTS`, `HSUART_RFR` = RTS). The Gen5 net name is not used for the role: nets are named from the peer's side, so a TX pin sits on a net called `UART_RXD`. The Gen5 signal only cross-checks the bus (UART vs I2C/SPI ...).
- **Function:** `qupN` from the SoC pin table. The table is read from `spi_profiles.json` (same Linux pinctrl driver), not copied. A SoC without a table gets the workbook's QUP name and a NEEDS REVIEW.
- **Controller:** one `&uartN` per QUP with `status`, `pinctrl-0` and the QUP wrapper. Only `uart2` and `uart9` are defined in the mainline SA8155P dtsi; any other label is marked as a guess (BSP trees name them differently). The device on the UART, console use and speed are not in the pin data and stay as review comments; 2-wire or 4-wire is stated from the roles found.
- **Left out, never guessed:** UARTs of the sensors subsystem (`UART_SSC_QUPn`), the safety island (`UART_SAIL_...`) and other SoC families (Telechips `UART_08`).
- **Rules shared with SPI:** board-wired control lines (Gen5 says UART, Selected is GPIO: debug-port select, UART enable) become `gpio` states tied to the UART of the same group; a Direction cell that contradicts the role is decided by the role and listed; ResetValue gives an output level (flagged); `--ai-check` is the data check only (the candidate judge is SPI/Ethernet only).
- The combined output (`--peripheral uart`, on by default) merges UART with the others. A QUP wrapper (`&qupv3_id_N`) enabled by both SPI and UART is written once.
- Test: `python scripts/uart_generator_test.py`.

## I2C

`app/i2c_generator.py` (profile `app/i2c_profiles.json`, tool `tool/i2c_dts_tool.py`, tab "Generate I2C files", API `POST /api/workbook/{id}/i2c-tool/generate`) works like the UART engine.

- **Which pins:** only those whose Selected Interface says I2C: `I2C_QUPn`, also `I2C_QUPn_SEk` on newer SoCs. The `Interfaces` capability list is never used.
- **Role (sda / scl)** comes from the pin's own PinMuxed Name. **Function:** `qupN` from the SoC pin table (read from `spi_profiles.json`, same Linux pinctrl driver). A SoC without a table gets the workbook's QUP name and a NEEDS REVIEW.
- **Controller:** one `&i2cN` per QUP with `status`, `pinctrl-0` and the QUP wrapper. The mainline SA8155P dtsi defines `i2c0` ... `i2c19`; other SoCs get a marked guess.
- **Devices on the bus:** the Gen5 nets of the pins name the device groups (`CPU_SUBPCB_I2C_1V8:I2C_SDA` -> SUBPCB). One pin on several nets is a shared bus: all groups are listed on the controller as a NEEDS REVIEW; addresses, compatibles and the bus speed (`clock-frequency`) are not in the pin data and are never invented.
- **Pull:** a workbook pull of NO_PULL on SDA / SCL is flagged (an I2C line needs a pull-up; the board must have an external one).
- **Left out, never guessed:** CCI (camera control interface, own driver and pin functions), I2C of the sensors subsystem (`I2C_SSC_QUPn`) and the safety island (`I2C_SAIL_...`), other SoC families (Telechips `I2C_03`). Enable / reset GPIOs of an I2C device belong to that device's own engine (for example the USB hub's `USB_HUB_I2C_EN`), not here.
- The combined output (`--peripheral i2c`, on by default) merges I2C with the others.
- Test: `python scripts/i2c_generator_test.py`.

## Shared pins (one GPIO on several nets)

A pin can sit on more than one Gen5 net. Its electrical setting (mux, drive, bias, direction) belongs to the pin, so it is generated ONCE and marked shared; which node owns it is a decision for a person.

- **UART / I2C:** the device groups of all nets are listed on the controller node.
- **USB (for example GPIO_92: `USB_HUB_I2C_EN` + `USB_PWR_EN`):** one pin state is generated and flagged `SHARED PIN`; only one node can claim a GPIO line (`gpios = <&tlmm N ...>`), the other should depend on it (for example through a shared regulator). The pin stays in the NEEDS REVIEW list and the combined report lists the decision. A pin that already has a node in your supplied file is left as it is.
- **AI data check:** several nets on one pin is normal and is no longer reported as a finding; a `not_used` / `remark_conflict` finding is dropped unless a quote itself says unused / reserved / not mounted / NC / DNP / spare.

### Software (GPIO) chip selects and hub-owned shared pins
- **SPI chip select without a native function.** A master chip select whose pin has no function for the selected QUP in the pin table, and whose workbook mux value names no other table function, is written as a plain GPIO pin state (`gpio_cs`) and listed on the controller as `<&tlmm N GPIO_ACTIVE_LOW>` for `cs-gpios` (active level and output level flagged). When the workbook mux value does name a table function (for example `qup_l5`), that function is still followed and the note offers the software alternative.
- **Shared pin with one hub net.** When one GPIO sits on several nets and exactly one of them names the hub (the Database text says HUB), the pin is decided as that hub's control line (for example its I2C enable) and labelled from it; the other nets are noted as depending on it. With no or several hub nets the owner stays a human decision.
- **I2C with no internal pull.** The workbook value is written as is and noted as normal when the board has an external pull-up; it is no longer an open decision.


## Non-Qualcomm workbooks (opt-in, unverified preview)

`backend/tool/generic_dts_tool.py` (API: `POST /api/workbook/{id}/generic-tool/generate`) writes a review-only preview for workbooks whose pins are not TLMM pins (e.g. Telechips TCC8050: `GPSB_n`, `UART_n`, `I2C_n` on `GPIO_A06`...). Pins, controllers and mux numbers come from Selected Interface and the workbook; the SoC's real pinctrl binding is unknown, so every block is stamped UNVERIFIED and `NEEDS REVIEW`. An independent checker re-reads the file against the workbook. `--ai-draft` (needs `generic_draft` in `LLM_FEATURES`) adds a separate, clearly unverified AI-written draft. The Qualcomm engines and their output are not affected.

## Hosting for a team

See `deploy/HOSTING.md` (Ubuntu: `deploy/ubuntu/install.sh`, Windows: `deploy/windows/install.ps1`). Opt-in settings: `DEVTREE_FRONTEND_DIR` (serve the web app from the backend), `DEVTREE_CORS_ORIGINS`, `LLM_DAILY_CALL_CAP`. All are off / unchanged when unset.

## GPIO control pins (reset / interrupt / enable / status)

`backend/tool/gpio_dts_tool.py` (UI tab "Generate GPIO control files", API `POST /api/workbook/{id}/gpio-tool/generate`) writes `&tlmm` pin states for pins whose selected function is plain GPIO (also `WUP_GPIO`). Python writes the file (function `gpio`, drive, bias, direction from the workbook; an output's boot level only from ResetValue, flagged) and an independent checker re-reads it. The role of a line comes from keyword rules on the signal name and only adds a consumer hint comment (e.g. `reset-gpios = <&tlmm 13 GPIO_ACTIVE_LOW>`). Boot straps, USB lines (written by the USB engine) and unused pins are listed, not generated. `--ai-roles` (feature `gpio_roles` in `LLM_FEATURES`): AI may suggest a role for lines the name does not explain; it must quote the workbook, and the suggestion is a comment only.

## Other SoC families (no TLMM numbers) in the SPI / UART / I2C / Combined tabs

When the Qualcomm engine finds no pin for a peripheral AND the workbook selects `GPSB_n` / `UART_n` / `I2C_n` controllers on pins that have no
TLMM number (for example Telechips TCC8050), the same tabs now show the result in the same layout: a pin-state file, a controller file, the report,
the open decisions and the independent check. The trigger is the data, never a project name; a workbook with TLMM-numbered pins never takes this path.
Everything is stamped UNVERIFIED: the SoC's real pinctrl binding is not known (code: `backend/app/generic_fallback.py`, test: `generic_fallback_test.py`).

USB tab/Combined for such workbooks: the VBUS-enable, over-current and hub-reset pins are written as UNVERIFIED plain GPIO pin states and, when a pin's signal names a USB instance and a VBUS/over-current role, an overlay with `&usbN` blocks in the Qualcomm 'controller' layout (pinctrl-0 plus NEEDS REVIEW comments for the gpio properties, mode and dwc3 child, which the workbook cannot state); the output level is never generated; bus pins stay in their own tab.

AI help for such workbooks (advice only, switched by `generic_draft` in `LLM_FEATURES`, now in the default): with "AI data check" / AI assistance on, SPI, UART, I2C and USB add an
"AI suggestion" section to the report - a draft pin-state fragment, or a suggested USB wiring - stamped UNVERIFIED, with pins outside the workbook flagged. It never changes a generated file.

AI second opinion (same switch, `generic_draft`): for a workbook on the non-Qualcomm path the report also gets a table of data problems the AI spotted (TX/RX swaps, a
pull setting that contradicts the signal, one controller with two mux numbers ...). Python keeps a finding only if the pin was one it sent and the quote occurs in that pin's own row;
the rest are dropped and counted. It never judges the SoC binding and never changes a file.

## Tier 3 - AI draft when a format cannot be mapped

Order of attempts for SPI / UART / I2C: (1) the verified engine for known formats, (2) the Python generic preview (UNVERIFIED), (3) with "AI data check" on and `generic_draft` enabled,
the AI reads the workbook rows that loosely match the peripheral (keywords in `backend/app/ai_rowdraft.py`, overridable per peripheral in `backend/data/rowdraft_keywords.json`) and drafts a DTS.
Python audits the draft: every pin must be a row it was sent, every mux / drive number must occur in that pin's row, polarity and invented-binding checks; failing lines keep their text and get an
`UNVERIFIED` tag. The file is role `ai_draft` and is never merged by Combined. With AI off the report says how many rows looked related and how to enable the draft.

## Profile layer and Display tab

* **Profile** (`backend/app/profile.py`, files in `backend/data/profiles/<project>.json`): the editable words that describe a workbook - keyword regexes that pick the rows
  of spi/uart/i2c/usb/eth/display (used by the AI draft from raw rows), controller-name prefixes, and the display rules (`scope`, `dedicated`, `ignore`, `roles`).
  Lookup order: project file, SoC file, built-in default. Python validates a profile against the real workbook (invalid regex = error; a rule that matches no row = warning).
  The AI can **propose** a profile (`generic_draft` in `LLM_FEATURES`); Python keeps only patterns that compile and match a row, and the result stays *not confirmed*
  until a person presses "Confirm and save profile" (CLI: `--save-profile`).
* **Display tab** (`display_dts_tool.py`, route `/api/workbook/{id}/display-tool/generate`): control pins (backlight / reset / interrupt / detect / enable / fault / standby)
  become pin states - the verified `&tlmm` path for TLMM-numbered pins, the UNVERIFIED generic `&pinctrl` preview for the others, both re-read by an independent check.
  LVDS / DSI / DP pads are listed as "not pinctrl"; a pin whose direction contradicts its name (a reset line marked IN) is raised as a decision. No panel timings,
  lane mapping or panel/bridge nodes are generated: they are not in a PinMux workbook. Display is standalone (not merged into Combined) to avoid writing a pin twice.
* **AI draft from raw rows** now also covers Ethernet (and USB when nothing at all could be generated, and Display when no pin matches).

### Primary / secondary columns
Row picking no longer greps every cell. The profile's `columns` say which fields are **primary** (what the pin is configured as: selected interface, pinmuxed name, interface group, function select - these decide membership), **secondary** (signal / net names - kept as lower confidence, marked `_confidence: secondary` for the AI and "Matched by" in the Display table) and **ignore** (field-name regexes of reference columns that list every alternate function of a pad - never used). If a workbook has none of the named columns, all non-ignored columns count as secondary, so a new layout still works. The AI can propose the column map (Python keeps only column names that exist); `validate` warns about missing or very sparse columns. Effect on the Suzuki workbook: Ethernet candidates 26 -> 0 (they came only from the reference column).

### Layout of the generic (non-Qualcomm) preview
The preview now uses the same shape as the standard engines: one node per signal (`gpsb_06_clk: gpsb_06_clk { mux { pins; function; } config { pins; bias; drive-strength; } }`), controller nodes list them in `pinctrl-0 = <&a &b ...>`. Only the parent (`&pinctrl` instead of `&tlmm`) and the UNVERIFIED banner differ.

## Workflow (tabs)
- **Use AI** (top right) is one switch for every tab. On: a second opinion on workbook data (never edits files); an AI draft only when nothing is found but related rows exist; a profile proposal (Settings tab, button) for unfamiliar wording. Off: Python only.
- Every result carries one trust badge, decided from the files: **Verified**, **Unverified preview**, **AI draft**, **Nothing found**. The **Overview** tab runs every peripheral once (no AI) and lists these states.
- **Settings** holds the profile for the project (column roles, wording rules): check against rows, optionally ask the AI to propose, confirm once. API: `/api/workbook/{id}/profile/inspect|save`; CLI: `backend/tool/profile_tool.py`.

## Python DTS / AI-corrected DTS / Changes (inside every peripheral tab)
With **Use AI** on, each tab's file area has three views: **Python DTS** (unchanged, the reference), **AI-corrected DTS** (a COPY with the AI's edits, red = Python's line, green = the AI's) and **Changes** (each edit with the AI's reason, or why Python refused it). It runs automatically after Python generates and reviews exactly the files shown (so options like families or kernel are respected). With Use AI off the tab looks as before.
The AI only proposes line edits (`replace` / `insert_after` / `delete` of a line that occurs exactly once). Python accepts an edit only if its line is found once, braces stay balanced, every pin it uses is already in the file or named by a workbook row, and it names no project/SoC. The copy never goes into Combined. When Python found nothing, the tab shows the AI draft instead (labelled, audited by Python). CLI: `backend/tool/ai_review_tool.py`; code: `backend/app/ai_review.py`, `frontend/src/components/ResultViews.tsx`.

## Known limit: heavy generate calls block the server
The generate routes are plain `async def` handlers that run synchronous code, so while one runs the server answers nothing else (a request for `/api/ai/status` waits behind it). The AI status is therefore fetched at page load, retried until the server answers, and shown as "checking…" (never "not configured") until then; the Overview tab runs its peripherals one at a time.


## What was checked (AI review evidence)
Under the AI-corrected view, a panel shows what the review rested on:
- **Python facts**: rows sent, nodes, pins, related rows left out, plus the guide's format checks (for example every `mux` block has a function) and a check that every pin in the file is a pin of the workbook. All counted by Python.
- **The AI's checklist**, labelled "AI opinion": what the AI says it compared. Not a proof.
- **What the AI received**: the workbook rows as markdown tables (rows used, and related rows left out with Python's reason) and the review guide.
The guide is `backend/app/review_guides/default.md` (a file named after the peripheral, such as `spi.md`, wins for that tab). Its json block lists the format checks Python runs. Long files are sent in pieces; edits are still applied to the whole file.
**Settings > Test the AI review** breaks one property in a copy of a real Python file and reports whether the AI proposes the fix (caught / partly / missed). Nothing is saved.

The AI's "problem" entries about drive-strength and function are cross-checked by Python against the rows (the drive number is read from the workbook's drive column: `x4`, `1: x4`, `4mA`; anything else is not checked). If Python finds no difference the entry is shown as "Disputed by Python". When the line an edit targets repeats in the file, the AI names a pin of the node and Python picks the occurrence inside that node.

## Cross-file checks (`backend/app/dts_check.py`)

Reads pin states from any set of `.dts`/`.dtsi` files (nested mux/config or flat style, tolerant of stray braces and comments) and reports:
pin states defined but referenced by no `pinctrl-N`, references with no state, labels defined twice (your file vs. a BSP file), and workbook
GPIOs that have a signal but no state. The USB tool appends a NEEDS REVIEW comment listing any state it generated that nothing references.
Reference (BSP/board) files only supply labels and references; nothing is ever edited. API: `POST /api/workbook/{id}/dts-check`.
Tests: `backend/scripts/dts_check_test.py`.

## QNX USB pass-through (`backend/app/qnx_pass.py`, QNX tab)

Datasheet values (core base, PHY base, interrupts) are given by the user; the tool parses and checks them (numbers, overlaps, repeated
interrupts, GIC range) and writes the QNX `pass loc` / `pass intr` lines and the gvm `.dtsi` type-loc / type-intr nodes. It knows no address.
The values can be read from a Linux USB `.dtsi` (`POST /api/qnx-pass/extract`: core base, PHY base, every interrupt; SPI n -> GIC n+32, PDC interrupts need the SoC's offset). Output: a gvm `.dtsi` in the vendor layout and plain `pass` lines. API: `POST /api/qnx-pass`. Tests: `backend/scripts/qnx_pass_test.py`.

## QNX: Check base DTS

Under the QNX hypervisor target, the **Check base DTS** tab takes the whole folder of base DTS files (Qualcomm's linked `.dts`/`.dtsi` set), merges them by node path, and compares the pass-through entries with your values (the same values as the USB pass-through tab).

- Each item is reported as OK, wrong (fixed in place), missing (added into the file that already holds that section), your decision (found at another address, tick to replace), or extra (left alone).
- Uploaded files are never edited. Fixes are written to copies (same folder layout, plus a report) and the copies are read again and re-checked.
- Matching is by address or interrupt number; names only suggest a decision. Your values are treated as the truth. USB only for now.
- API: `POST /api/qnx-check` (multipart: `spec`, `files`, `pdc_offset`, `guest`, `accept`). Test: `scripts/qnx_check_test.py`.

### Base file and include chain (Linux .dts/.dtsi, and gvm)

Upload the whole vendor folder, choose the **base file** (a `.dts`), and the check follows its `#include "..."` lines through the uploaded files, in include order, and ignores every file it does not reach.

- An included file that is not in the folder is listed as **file not found**, with the file that includes it. `<...>` system headers are not part of the folder and are not checked.
- Linux mode reads each USB controller (reg-names `core_base`), its PHY (`hsusb_phy_base`, found through the dwc3 `usb-phy`) and its interrupts, then compares with your values. Wrong values are fixed in place; a missing interrupt is appended to `interrupts-extended` / `interrupt-names` (trigger type assumed, flagged). A missing controller or register block is reported, not invented.
- PDC offset is optional for Linux files: `pdc N` values are compared with the file's PDC pins directly; it is needed only to compare a plain GIC number with a PDC pin.
- The linked files are shown as a tree (`LinkedFilesTree.tsx`): each file carries a badge per checked component. Every result item has a `component` field (USB now), so later components (UART, SPI, I2C ...) appear in the tree without UI changes.
- Code: `app/linux_usb_check.py`; test: `scripts/linux_usb_check_test.py`. API: `POST /api/qnx-check` with `format=linux|qnx` and `base`.

## The five-step flow

The app is one flow, the same for every target: **1 Environment** (Linux or QNX hypervisor) -> **2 Data** -> **3 Base files** -> **4 Check and fix** -> **5 Export**.

- **Data.** Linux: the pin-mux workbook works as before (upload, structure check, UART/SPI/I2C/GPIO/... tabs) and is optional for the base-file check. Both targets: the component values (typed for now; Qualcomm's defaults can fill them later). Values, PDC offset, target and base file are kept in the browser, so a refresh keeps them. The folder itself has to be chosen again.
- **Base files.** Choose the folder and the base file. The `#include` chain is followed and shown as a tree; an included file that is not in the folder is marked **file not found**. Names in your data that match no controller are matched by `core_base` address (Python); the AI is asked only for the rest. Nodes that have no data from you are listed (gap hints).
- **Check and fix.** Wrong values are fixed in copies. For each item that is not found, you choose where it goes: the suggested file (the one that already holds related items), another linked file, or a new file created beside the base file and included from it. Nothing is added until you choose (`placement` in `POST /api/qnx-check`). On Linux files a different file gets an override block (`&label { interrupts-extended = ...; }`) and is only allowed if it is read after the controller's own file. After every run the result is read again and re-checked.
- **Export.** Changed files, a zip in the same folder layout, the report and the diffs.

### AI in the flow (all optional, switch "Use AI")

The AI only reads, explains, proposes and warns. Python builds the facts and keeps an answer only after checking it. Every task also works with the AI off.

| Task | What the AI does | What Python checks |
|---|---|---|
| Summary | Plain-language wording of the result | No number may appear that is not in the result |
| Review of the changes | Concerns about the diff | Each concern needs a quote that occurs in the diff |
| Gap hints | Which unused nodes look like peripherals | The label must exist and the quote must be its compatible string |
| Name matching | Maps your name to a controller label | Address match first; the label must be on the list |
| Datasheet text to values | Writes value lines from pasted text | Every number must occur in the pasted text; the lines go through the normal parser |
| Placement tie-break | Picks among candidate files | The answer must be one of the options |

Feature name `generic_draft` (already in `LLM_FEATURES`). Code: `app/dts_ai.py`, route `POST /api/dts-ai`. Test: `scripts/dts_ai_test.py` (a fake model, since the real one needs the Bosch gateway).

**When the USB controller is in no linked file (Linux):** the check asks one question, which file it should go into (a linked file, or a new file included from the base). After you choose, it writes the controller, its PHY and the interrupts from your values only, then reads the result again to verify it. Compatible, clocks, resets and supplies are left as a comment for the platform to fill in.

## Reference documents (Linux, USB first)

Step 2 has one slot per component. Add the vendor's documents for it (PDF or text); each component only reads its own files. Documents stay in the server's memory, are never saved, and are forgotten on restart or when removed.

- **Reading.** Python reads the regular tables (interrupt tables, memory map) with page and exact line (`ref_docs.py`). The page's own note about the interrupt offset is applied; a table without a note borrows the document's and is flagged.
- **Search.** `ref_index.py` splits pages into chunks and ranks them (BM25, no service). `scripts/ref_index_eval.py` scores retrieval on any set of PDFs.
- **AI (only when a table does not hold a value, and only when "Use AI" is on).** It rewrites the question into the document's words and reads the best passages. Python keeps the answer only if the quote occurs word for word in that passage and the address is written in the quote.
- **Review by default.** A value that came from a document is analysed but never applied until you tick it in Check and fix. A missing interrupt from a document is never added, because the document does not say whether it is a GIC or a PDC interrupt. A value you change in step 2 is your own and is applied as before.
- **Components** are entries in `components.py`; a new component needs its entry, its check, and its documents.
- Addresses from documents are compared without a size (`core_base = 0x..., size=any`); sizes in memory maps are not reliable.
- QNX does not use documents yet.

**Testing the AI on your documents.** In step 2, "Test the AI on these documents" (needs "Use AI" on) asks the AI for the same facts Python reads exactly from the tables, without showing it Python's answer, and reports: table rows found, extra facts, anything invented on pages with no table, answers Python threw away, and base addresses found by search. Nothing from the documents is stored. Run it on your real model before relying on the AI parts.

### Several people at once (reference documents)

- Each browser gets a random private id (`devtree.sid` in its local storage) sent as the `X-Session` header. Reference documents are kept in server memory **per session**: another person cannot read them, Remove only affects your own copy, and the limit of 12 documents per component is per session. Sessions idle for 4 hours are dropped (checked on every call, no background job); at most 40 sessions are kept. Calls without a session id share one default space (used by the tests).
- The reference routes are plain functions, so FastAPI runs them in its thread pool and a slow AI call does not stall other users. At most 3 AI runs go at the same time across all users; a fourth waits up to 60 s and then gets "try again in a minute" (HTTP 429). Reading without AI is never held up.
- Run with **one** uvicorn worker (as in the restart command): documents live in that process's memory. With several workers a person would randomly get "add them again".
- On opening the app with saved work, a "Welcome back" bar offers "Continue where I left off" or "Start new". Start new clears the saved state and removes the documents from the server.

### Document chips, notes and conflicts

- Each document gets a **chip** (a guess: the most frequent part-number-like word, letters plus 4-5 digits, in the file name and first pages). It can be edited. Documents of different chips are never read together: a selector picks the chip to read.
- A soft warning appears (Data step once the base files are chosen, and on the Check screen) when no base file path mentions the chip. It asks for a look; it does not block.
- "About your documents" on the Check screen lists: chip warnings, values where two documents disagree, what the documents could not cover (for example a controller in the memory map without an interrupt table), and controllers in the base files that the values do not mention.
- An address in the table that differs from the document's own node name (`name@address`) is flagged for review. When the AI picks an address line, only the number Python reads from the line is used.
- The summary says how many changes are waiting for the person's OK, and that "everything that was applied" matches.
