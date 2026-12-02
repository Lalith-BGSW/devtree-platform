#!/usr/bin/env python3
"""
Display DTS tool - the display's control pins (backlight / panel reset / interrupt / detect / enable) as pin states, plus a list of the pads that are not pinctrl.

  python display_dts_tool.py --excel board.xlsx --project CCS20 --out-dir out/
  python display_dts_tool.py --excel board.xlsx --project X --propose-profile      # AI proposes the profile's patterns; Python keeps only those that match rows
  python display_dts_tool.py --excel board.xlsx --project X --profile my.json      # use / check a profile file

Which pins count as display pins comes from the profile (backend/data/profiles/<project>.json, else the built-in default) - editable, never a project name.
Output: <project>_display_pinmux.dtsi.  Panel timings, lane mapping and panel / bridge nodes are not in a PinMux workbook and are not generated.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import usb_dts_tool as _u
from app import display_generator as dg, dts_style, generic_fallback as _gf, gpio_generator as eg, profile as _pr


class DisplayToolResult:
    def __init__(self):
        self.text, self.files, self.bundle_notes, self.items = "", [], [], []
        self.pins, self.dedicated, self.elsewhere, self.left_out = [], [], [], []
        self.verification, self.soc, self.report_text, self.dtc_result = None, None, "", None
        self.validation_problems, self.ai_ledger, self.overview = [], [], {}
        self.profile, self.profile_check, self.profile_proposal = None, None, None
        self.exit_code = 0


def _text_of(r):
    try:
        return " | ".join(x for x in (str(r.fields.get("gen5_signal_name") or ""), _u.net_trace_full(r) or "", _u.remark(r) or "") if x)
    except Exception:
        return pr_text(r)


def pr_text(r):
    return _pr.record_text(r)


def _ledger(res, feature, label, before, after, status, effect):
    res.ai_ledger.append({"feature": feature, "label": label, "switch": "On", "calls": after["calls"] - before["calls"],
                          "tokens": (after["prompt_tokens"] - before["prompt_tokens"]) + (after["completion_tokens"] - before["completion_tokens"]),
                          "status": status, "effect": effect})


def run(args) -> DisplayToolResult:
    res = DisplayToolResult()
    if getattr(args, "list_projects", False):
        print("Projects in this workbook: " + ", ".join(_u.list_projects(args.excel)))
        return res
    if not args.project:
        raise SystemExit("--project is required (use --list-projects to see the names)")
    parsed, records, soc = _u.load_records(args.excel, args.project)
    res.soc = soc
    prof = _pr.load(args.project, soc)
    pf = getattr(args, "profile", None)
    if pf:
        try:
            prof = _pr._merge(_pr.DEFAULT, json.load(open(pf, encoding="utf-8")))
            prof["source"] = os.path.basename(pf)
        except Exception as e:
            raise SystemExit(f"profile {pf!r}: {e}")
    elif isinstance(getattr(args, "profile_json", None), dict):
        prof = _pr._merge(_pr.DEFAULT, args.profile_json)
        prof["source"] = "profile sent from the screen"
    bad = _pr.problems(prof)
    if bad:
        raise SystemExit("profile cannot be used: " + "; ".join(bad[:6]))
    _pr.set_active(prof)
    from app import llm_client as _llm
    if getattr(args, "propose_profile", False):
        b = dict(_llm.usage_totals)
        res.profile_proposal = _pr.propose(records, args.project, soc, _text_of)
        _ledger(res, "generic_draft", "Profile proposal (patterns that describe this workbook)", b, dict(_llm.usage_totals),
                "ran" if res.profile_proposal["status"] == "ok" else "not available",
                res.profile_proposal.get("note", "") + " Nothing is used until a person confirms it.")
        if res.profile_proposal["status"] == "ok" and getattr(args, "use_proposal", False):
            prof = res.profile_proposal["profile"]
            _pr.set_active(prof)
    res.profile = prof
    res.profile_check = _pr.validate(prof, records, _text_of)

    sel = dg.select(records, prof, eg._gpio_of, _text_of)
    ctl = sel["controls"]
    res.dedicated, res.elsewhere = sel["dedicated"], sel["elsewhere"]
    tl = [c for c in ctl if c["tlmm"] and c["function"] == "gpio"]
    gen_recs = [c["rec"] for c in ctl if c["tlmm"] is None]
    odd = [c for c in ctl if c["tlmm"] and c["function"] != "gpio"]
    want = {c["tlmm"] for c in tl}
    exc = sorted({g for r in records for g in [eg._gpio_of(r)[1]] if g and g not in want})
    parts, pm_text = [], ""
    tl_text = ""
    if tl:
        g = eg.generate(records, soc, args.project, exc, [])
        tl_text = g["text"]
        res.items += [i for i in g["items"] if i["kind"] == "decision"]
        parts.append(tl_text)
    gen = _gf.build_gpio(gen_recs, args.project, eg._gpio_of) if gen_recs else None
    if gen:
        parts.append(gen["text"])
        res.items.append({"kind": "decision", "text": "Control pins of a SoC without TLMM numbers are written as plain GPIO states: how the BSP expresses direction and output level is not known."})
    for c in odd:
        res.left_out.append({"pin": c["pin"], "signal": c["signal"], "reason": f"selected as {c['function']} (not plain GPIO): written by the peripheral that owns it, listed here for completeness"})
    ai_t3 = None
    if not parts and getattr(args, "ai_check", False) and not tl and not gen_recs:
        b = dict(_llm.usage_totals)
        ai_t3, why = _gf.build_ai(records, args.project, "display", soc)
        if ai_t3:
            parts.append(ai_t3["text"])
            _ledger(res, "generic_draft", "AI draft from raw display rows", b, dict(_llm.usage_totals), "ran", f"{len(ai_t3['pins'])} pin(s) drafted - UNVERIFIED")
        elif why:
            res.items.append({"kind": "info", "text": "No draft could be made: " + why})
    elif not parts:
        h = _gf.rows_hint(records, "display")
        if h:
            res.items.append({"kind": "info", "text": h})
    res.text = "\n".join(parts)
    # every control line the profile found, with its role - the person reads this before trusting the roles
    for c in ctl:
        res.pins.append({"pin": c["pin"], "signal": c["signal"], "role": c["role"], "rule": c["rule"], "function": c["function"],
                         "direction": c["direction"] or "?", "confidence": c["confidence"], "path": "TLMM (verified path)" if c["tlmm"] else "generic (UNVERIFIED)"})
    roles = sorted({c["role"] for c in ctl})
    for c in ctl:
        d_ = (c["direction"] or "").upper()
        if (c["role"] in ("reset", "enable", "backlight", "standby", "test") and d_.startswith("IN")) or (c["role"] in ("fault", "interrupt", "detect") and d_.startswith("OUT")):
            res.items.append({"kind": "decision", "text": f"{c['pin']} ({c['signal'].split(':')[-1]}): the workbook says direction {c['direction']} but the name reads as a {c['role']} line - check the workbook cell"})
    if "other" in roles:
        res.items.append({"kind": "decision", "text": f"{sum(c['role']=='other' for c in ctl)} display-related pin(s) match no role rule (role 'other'): add a rule in the profile or confirm they are plain GPIO"})
    res.items.append({"kind": "info", "text": "Panel timings, LVDS/DSI lane mapping, panel and bridge compatibles and the power-up sequence are not in a PinMux workbook: no display node is generated."})
    problems, res.dtc_result = _u.validate(res.text) if res.text and not ai_t3 else ([], None)
    res.validation_problems = problems
    if res.text:
        if ai_t3:
            res.files = _gf.make_files(ai_t3, args.project, "display", "display_dts_tool")
        else:
            if tl and not gen_recs:
                # every pin went through the verified TLMM engine: the standard header and layout, no UNVERIFIED banner
                bundle = dts_style.build_bundle(res.text, args.project, {}, generator="display_dts_tool", peripheral="display")
                res.files = bundle["files"]
                res.bundle_notes += bundle["notes"]
            else:
                res.files = _gf.make_files({"text": res.text, "ctrl_text": ""}, args.project, "display", "display_dts_tool")
        od = getattr(args, "out_dir", None)
        if od:
            os.makedirs(od, exist_ok=True)
            for f in res.files:
                with open(os.path.join(od, f["name"]), "w", encoding="utf-8", newline="") as fh:
                    fh.write(f["text"])
    wrong, amb, unv, ok = [], [], [], 0
    if ai_t3:
        v0 = _gf.verify(res.files, records, "display", eg._gpio_of)
        wrong, unv, ok = v0["wrong"], v0["unverifiable"], v0["ok"]
    else:
        if tl:
            v1 = eg.verify_text(tl_text, records, exc, [])
            wrong += v1["wrong"]; amb += v1["ambiguous"]; unv += v1["unverifiable"]; ok += v1["ok"]
        if gen:
            v2 = _gf.verify_gpio([{"role": "pinmux", "text": gen["text"]}], gen_recs, eg._gpio_of)
            wrong += v2["wrong"]; unv += v2["unverifiable"]; ok += v2["ok"]
    res.verification = {"wrong": wrong, "ambiguous": amb, "unverifiable": unv, "ok": ok}
    decisions = sum(1 for i in res.items if i["kind"] == "decision")
    n = len(ctl)
    if ai_t3:
        status, head = "needs_decisions", f"UNVERIFIED AI DRAFT from the workbook's display rows - {len(wrong)} line(s) failed Python's check"
    elif problems or wrong:
        status, head = "problems", f"{len(problems) + len(wrong)} problem(s) found - read them before using the file"
    elif not n:
        status, head = "nothing", "No display-related pin matched the profile's rules" + (f" ({len(res.dedicated)} dedicated display pad(s) listed - not pinctrl)" if res.dedicated else "")
    elif gen_recs and not tl:
        status, head = "needs_decisions", f"UNVERIFIED preview: {len(gen['pins']) if gen else 0} display control pin(s); {len(res.dedicated)} dedicated pad(s) listed"
    else:
        status, head = ("needs_decisions" if decisions > 1 or amb else "complete"), f"{n} display pin(s) found, {ok} confirmed by the independent check; {len(res.dedicated)} dedicated pad(s) listed"
    res.overview = {"status": status, "headline": head, "pin_states": n, "dedicated": len(res.dedicated), "elsewhere": len(res.elsewhere), "open_decisions": decisions,
                    "roles": roles, "profile": prof.get("source"), "profile_confirmed": bool(prof.get("confirmed")),
                    "verifier": {"wrong": len(wrong), "ambiguous": len(amb), "unverifiable": len(unv), "ok": ok}, "files": [f["name"] for f in res.files]}
    L = [f"# Display report - {args.project}", "", f"**{head}**", "", f"SoC: {soc or 'unknown'} | profile: {prof.get('source')}" + ("" if prof.get("confirmed") else " (NOT CONFIRMED)"), "",
         "## Display control pins", ""]
    L += (["| Pin | Signal | Role | Rule | Function | Direction | Matched by | Path |", "|---|---|---|---|---|---|---|---|"] +
          [f"| {p['pin']} | {(p['signal'] or '-').splitlines()[0]} | {p['role']} | {p['rule'] or '-'} | {p['function']} | {p['direction']} | {p['confidence']} | {p['path']} |" for p in res.pins]) if res.pins else ["None."]
    L += ["", "## Dedicated pads (not pinctrl - no state generated)", ""] + ([f"- {d['pin']}: {d['signal'] or '-'}" for d in res.dedicated] or ["None."])
    L += ["", "## Written by another tab", ""] + ([f"- {d['pin']} ({d['where']}): {d['signal'] or '-'}" for d in res.elsewhere] or ["None."])
    if res.left_out:
        L += ["", "## Left out", ""] + [f"- {x['pin']}: {x['reason']}" for x in res.left_out]
    L += ["", "## Open items", ""] + ([f"- [{i['kind']}] {i['text']}" for i in res.items] or ["None."])
    L += ["", "## Independent check", "", f"{len(wrong)} wrong | {len(amb)} ambiguous | {len(unv)} unverifiable | {ok} confirmed OK"] + [f"- WRONG {w}" for w in wrong]
    pc = res.profile_check
    L += ["", "## Profile check", "", f"{len(pc['errors'])} error(s), {len(pc['warnings'])} rule(s) matching no row"] + [f"- ERROR {e}" for e in pc["errors"]] + [f"- {w}" for w in pc["warnings"][:12]]
    if res.profile_proposal:
        pp = res.profile_proposal
        L += ["", "## AI profile proposal (not confirmed)", "", pp.get("note", "")] + [f"- dropped {d}" for d in pp.get("dropped", [])]
    res.report_text = "\n".join(L) + "\n"
    if status == "problems":
        res.exit_code = 2
    return res


def build_argparser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--excel")
    ap.add_argument("--project")
    ap.add_argument("--list-projects", action="store_true")
    ap.add_argument("--profile", help="profile JSON file to use instead of backend/data/profiles/<project>.json")
    ap.add_argument("--propose-profile", action="store_true", help="AI proposes the profile's patterns (needs generic_draft in LLM_FEATURES)")
    ap.add_argument("--use-proposal", action="store_true", help="use the AI proposal for this run (still UNCONFIRMED)")
    ap.add_argument("--save-profile", action="store_true", help="save the profile used (after --use-proposal this confirms it) to backend/data/profiles/")
    ap.add_argument("--ai-check", action="store_true", help="AI draft from raw rows when no display pin is found")
    ap.add_argument("--out-dir")
    return ap


def main(argv=None):
    args = build_argparser().parse_args(argv)
    if not args.excel:
        raise SystemExit("--excel is required")
    res = run(args)
    if args.save_profile and res.profile:
        res.profile["confirmed"] = True
        res.profile.setdefault("name", _pr.slug(args.project))
        res.profile["name"] = res.profile.get("name") if res.profile.get("name") not in (None, "default") else _pr.slug(args.project)
        print("Profile saved: " + _pr.save(res.profile, res.profile["name"]))
    if res.report_text:
        print(res.report_text)
    return res.exit_code


if __name__ == "__main__":
    sys.exit(main())
