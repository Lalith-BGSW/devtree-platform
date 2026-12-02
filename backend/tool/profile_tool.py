"""Workbook settings: the profile (which columns decide, which wording counts) for ONE project, shown once for every tab.

  python profile_tool.py --excel board.xlsx --project X                    # show columns, the profile in force and whether rules fit the rows
  python profile_tool.py --excel board.xlsx --project X --propose          # AI proposes a profile (Python keeps only what matches rows)
  python profile_tool.py --excel board.xlsx --project X --profile p.json --save   # confirm and save

Nothing is project-specific: the profile is data, found by project name then SoC name, else the built-in default.  AI only proposes; a person confirms.
"""
import argparse, json, os, sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_here, ".."))
sys.path.insert(0, _here)
import usb_dts_tool as _u
from app import profile as _pr
from display_dts_tool import _text_of


def inspect(excel, project, profile_json=None, propose=False):
    parsed, records, soc = _u.load_records(excel, project)
    prof = _pr.load(project, soc)
    if isinstance(profile_json, dict):
        prof = _pr._merge(_pr.DEFAULT, profile_json)
        prof["source"] = "profile sent from the screen"
    bad = _pr.problems(prof)
    if bad:
        raise SystemExit("profile cannot be used: " + "; ".join(bad[:6]))
    out = {"soc": soc, "rows": len(records), "columns": _pr.column_report(records), "profile": prof, "proposal": None}
    if propose:
        pp = _pr.propose(records, project, soc, _text_of)
        out["proposal"] = pp           # includes the proposed profile; the caller shows it, a person decides
    chk = _pr.validate(prof, records, _text_of)
    out["check"] = chk
    # "unfamiliar wording": the columns the profile calls primary/secondary are missing or nearly empty in this workbook
    out["unfamiliar"] = [w for w in chk["warnings"] if w.startswith("columns.")]
    out["confirmed"] = bool(prof.get("confirmed")) and prof.get("source") != "built-in default"   # confirmed = a person saved it for this project/SoC
    return out


def save(project, profile):
    bad = _pr.problems(profile)
    if bad:
        raise SystemExit("profile cannot be saved: " + "; ".join(bad[:6]))
    profile = dict(profile)
    profile["confirmed"] = True
    profile["name"] = _pr.slug(project) or "project"
    return os.path.basename(_pr.save(profile, profile["name"]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--excel", required=True)
    ap.add_argument("--project", required=True)
    ap.add_argument("--profile")
    ap.add_argument("--propose", action="store_true")
    ap.add_argument("--save", action="store_true")
    a = ap.parse_args(argv)
    pj = json.load(open(a.profile, encoding="utf-8")) if a.profile else None
    r = inspect(a.excel, a.project, pj, a.propose)
    print(f"{a.project}: {r['rows']} rows, profile {r['profile'].get('source')}{'' if r['confirmed'] else ' (not confirmed)'}")
    for w in r["unfamiliar"]:
        print("  note:", w)
    if a.save:
        print("saved", save(a.project, (r["proposal"] or {}).get("profile") if r["proposal"] and r["proposal"].get("status") == "ok" and not pj else r["profile"]))


if __name__ == "__main__":
    main()
