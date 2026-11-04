#!/usr/bin/env python3
"""
GPIO-control DTS tool - plain GPIO pins (reset / interrupt / enable / status lines) as TLMM pin states.

  python gpio_dts_tool.py --excel board.xlsx --project CCS20 --kernel 6.6 --out-dir out/
  python gpio_dts_tool.py --excel board.xlsx --project CCS20 --ai-roles       # AI suggests roles for lines the name does not explain

Python writes the file and an independent checker re-reads it.  AI (only with --ai-roles) can add a "suggestion, not used" comment per line.
  --include-pin GPIO_38    add a pin the workbook does not select as plain GPIO       --exclude-pin GPIO_81    drop a pin
Output: <project>_gpio_pinmux.dtsi (&tlmm pin states).  Consumer nodes are not generated: the devices that use these lines are not in the pin data.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import usb_dts_tool as _u
from app import dts_style, gpio_generator as eg


class GpioToolResult:
    def __init__(self):
        self.text, self.files, self.bundle_notes, self.items = "", [], [], []
        self.pins, self.left_out, self.roles = [], [], {}
        self.verification, self.kernel_resolution = None, None
        self.soc, self.report_text, self.dtc_result = None, "", None
        self.validation_problems, self.ai_roles, self.ai_ledger, self.overview = [], None, [], {}
        self.exit_code = 0


def run(args) -> GpioToolResult:
    res = GpioToolResult()
    if getattr(args, "list_projects", False):
        print("Projects in this workbook: " + ", ".join(_u.list_projects(args.excel)))
        return res
    if not args.project:
        raise SystemExit("--project is required (use --list-projects to see the names)")
    parsed, records, soc = _u.load_records(args.excel, args.project)
    res.soc = soc
    inc = [p for raw in (getattr(args, "include_pin", None) or []) for p in str(raw).split(",") if p.strip()]
    exc = [p for raw in (getattr(args, "exclude_pin", None) or []) for p in str(raw).split(",") if p.strip()]
    for p in inc + exc:
        if not re.fullmatch(r"(?i)\s*gpio[_ ]?\d+\s*|\s*\d+\s*", p):
            raise SystemExit(f"pin {p!r}: expected GPIO_N")
    g = eg.generate(records, soc, args.project, exc, inc)
    if getattr(args, "ai_roles", False) and g["pins"]:
        from app import gpio_ai, llm_client as _llm
        before = dict(_llm.usage_totals)
        res.ai_roles = gpio_ai.classify(g["pins"], records)
        if res.ai_roles["roles"]:
            g = eg.generate(records, soc, args.project, exc, inc, ai_roles=res.ai_roles["roles"])
        now = dict(_llm.usage_totals)
        res.ai_ledger.append({"feature": "gpio_roles", "label": "Role suggestions for unnamed GPIO lines", "switch": "On",
                              "calls": now["calls"] - before["calls"],
                              "tokens": (now["prompt_tokens"] - before["prompt_tokens"]) + (now["completion_tokens"] - before["completion_tokens"]),
                              "status": res.ai_roles["status"], "effect": res.ai_roles["note"] + " - comments only, no property was changed"})
    res.text, res.pins, res.left_out, res.items, res.roles = g["text"], g["pins"], g["left_out"], g["items"], g["roles"]
    problems, res.dtc_result = _u.validate(res.text) if res.text else ([], None)
    res.validation_problems = problems
    if res.text:
        bundle = dts_style.build_bundle(res.text, args.project, {}, generator="gpio_dts_tool", peripheral="gpio")
        res.files = bundle["files"]
        res.bundle_notes += bundle["notes"]
        od = getattr(args, "out_dir", None)
        if od:
            os.makedirs(od, exist_ok=True)
            for f in res.files:
                with open(os.path.join(od, f["name"]), "w", encoding="utf-8", newline="") as fh:
                    fh.write(f["text"])
    res.verification = eg.verify_text(res.text, records, exc, inc) if res.text else {"wrong": [], "ambiguous": [], "unverifiable": [], "ok": 0}
    v = res.verification
    decisions = sum(1 for i in res.items if i["kind"] == "decision")
    if problems or v["wrong"]:
        status, head = "problems", f"{len(problems) + len(v['wrong'])} problem(s) found - read them before using the file"
    elif not res.pins:
        status, head = "nothing", "No plain GPIO pin is selected in this project"
    elif decisions or g["review_lines"]:
        status, head = "needs_decisions", f"Generated and verified - {decisions} decision(s) and {g['review_lines']} NEEDS REVIEW line(s) for a person"
    else:
        status, head = "complete", "Generated and verified - nothing left to decide"
    res.overview = {"status": status, "headline": head, "pin_states": len(res.pins), "left_out": len(res.left_out), "review_lines": g["review_lines"],
                    "open_decisions": decisions, "roles": res.roles, "verifier": {k: (len(v[k]) if isinstance(v[k], list) else v[k]) for k in v},
                    "files": [f["name"] for f in res.files]}
    L = [f"# GPIO control report - {args.project}", "", f"**{head}**", "", f"SoC: {soc or 'unknown'}", "", "## Pins generated", ""]
    if res.pins:
        L += ["| Pin | Signal | Role | Direction | Drive | Bias | AI role (suggestion) |", "|---|---|---|---|---|---|---|"]
        L += [f"| {p['pin']} | {p['signal'].splitlines()[0] if p['signal'] else '-'} | {p['role']}{' (active low)' if p['active_low'] else ''} | {p['direction'] or '?'} | {p['drive'] or '?'} | {p['bias'] or '?'} | {p['ai_role'] or '-'} |" for p in res.pins]
    else:
        L.append("None.")
    L += ["", "## Left out", ""] + ([f"- {x['pin']} {x['signal'].splitlines()[0] if x['signal'] else ''}: {x['reason']}" for x in res.left_out] or ["Nothing."])
    L += ["", "## Open items", ""] + ([f"- [{i['kind']}] {i['text']}" for i in res.items] or ["None."])
    L += ["", "## Independent check", "", f"{len(v['wrong'])} wrong | {len(v['ambiguous'])} ambiguous | {len(v['unverifiable'])} unverifiable | {v['ok']} confirmed OK"]
    L += [f"- WRONG {w}" for w in v["wrong"]] + [f"- ambiguous {w}" for w in v["ambiguous"]]
    if res.ai_roles:
        L += ["", "## AI", "", f"{res.ai_roles['status']}: {res.ai_roles['note']}"]
    res.report_text = "\n".join(L) + "\n"
    if status == "problems":
        res.exit_code = 2
    return res


def build_argparser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--excel")
    ap.add_argument("--project")
    ap.add_argument("--list-projects", action="store_true")
    ap.add_argument("--include-pin", action="append")
    ap.add_argument("--exclude-pin", action="append")
    ap.add_argument("--ai-roles", action="store_true", help="AI suggests roles for lines the name does not explain (needs gpio_roles in LLM_FEATURES)")
    ap.add_argument("--kernel")
    ap.add_argument("--out-dir")
    return ap


def main(argv=None):
    args = build_argparser().parse_args(argv)
    if not args.excel:
        raise SystemExit("--excel is required")
    res = run(args)
    if res.report_text:
        print(res.report_text)
    return res.exit_code


if __name__ == "__main__":
    sys.exit(main())
