"""AI review: a second, AI-corrected COPY of a Python-generated result, next to the untouched Python file.

  python ai_review_tool.py --excel board.xlsx --project X --kind spi [--note "the flash pins look wrong"] --out-dir out/

Python generates and verifies; the AI only reads the generated file and the workbook rows and proposes line edits to a copy (app/ai_review.py).
Python accepts or refuses each edit. Both files are returned: <name> (Python) and <name>.ai_corrected (AI copy, never merged into Combined).
"""
import argparse, os, re, shutil, sys, tempfile

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_here, ".."))
sys.path.insert(0, _here)
import usb_dts_tool as _u
from app import ai_review as ar, ai_rowdraft as _rd, llm_client, profile as _pr
from display_dts_tool import _text_of


KINDS = ("usb", "eth", "spi", "uart", "i2c", "gpio", "display")


def _mod(kind):
    import importlib
    return importlib.import_module({"usb": "usb_dts_tool", "eth": "eth_dts_tool", "spi": "spi_dts_tool", "uart": "uart_dts_tool",
                                    "i2c": "i2c_dts_tool", "gpio": "gpio_dts_tool", "display": "display_dts_tool"}[kind])


def run_kind(excel, project, kind):
    """-> {name: text} of the files this tool would write, with no AI."""
    d = tempfile.mkdtemp(prefix="aireview_")
    try:
        m = _mod(kind)
        argv = ["--excel", excel, "--project", project, "--out-dir", os.path.join(d, "files")]
        if kind == "usb":
            argv += ["--out", os.path.join(d, "usb.dtsi"), "--report", os.path.join(d, "report.md")]
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            res = m.run(m.build_argparser().parse_args(argv))
        return {f["name"]: f.get("text") or "" for f in (getattr(res, "files", None) or []) if isinstance(f, dict)}
    except SystemExit:
        return {}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _row(r, keep=70):
    return {k: str(v)[:keep] for k, v in r.fields.items() if v not in (None, "") and not str(k).startswith("_")}


def review(excel, project, kind, note="", use_ai=True, files=None):
    """-> {status, files:[{name, python, ai_copy, edits, diff, accepted}], notes, calls}"""
    parsed, records, soc = _u.load_records(excel, project)
    # the files the person is looking at (sent by the screen, so options such as families/kernel are respected); else a default run
    py = {n: t for n, t in (files or {}).items() if isinstance(n, str) and isinstance(t, str) and t.strip()} or run_kind(excel, project, kind)
    if not py:
        return {"status": "nothing_found", "files": [], "notes": ["Python found nothing to generate for this peripheral, so there is nothing to review."], "calls": 0}
    client = llm_client.get_client(_pr.FEATURE) if use_ai else None
    if client is None:
        return {"status": "unavailable", "files": [], "calls": 0,
                "notes": ["Switch on Use AI." if not use_ai else "AI is not configured or 'generic_draft' is not in LLM_FEATURES."]}
    texts = [_pr.record_text(r, _text_of) for r in records]
    blob = "\n".join(texts)
    forbidden = [project, soc or ""]
    kws = _rd.keywords(kind) if kind in _rd.DEFAULT_KEYWORDS else []
    guide_md, spec = ar.load_guide(kind)
    ball_names = {str(r.fields.get("ball_name") or "") for r in records}
    known = blob + "\n" + "\n".join(" ".join(str(v) for v in r.fields.values() if v not in (None, "")) for r in records)
    out, notes, calls = [], [], 0

    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    rec_keys = []
    for r, t in zip(records, texts):
        allv = " ".join(str(v) for k, v in r.fields.items() if v not in (None, "") and not str(k).startswith("_"))
        ks = {norm(w) for w in re.findall(r"[A-Za-z0-9_]+", t + " " + allv)}
        ks.discard("")
        rec_keys.append(ks)

    def pick(pins):
        keys = {norm(p) for p in pins}
        used, other = [], []
        for r, t, ks in zip(records, texts, rec_keys):
            if keys & ks:
                used.append(_row(r))
            elif kws and any(k.search(t) for k in kws):
                other.append(dict(_row(r), python_reason="matches this peripheral's keywords but its pin is not in the file"))
        return used, other

    all_pins = set().union(*[ar._pins_in(t) for t in py.values()]) if py else set()
    sibling = "\n".join(t for t in py.values() if ar._pins_in(t))
    for name, text in py.items():
        pins = ar._pins_in(text)
        consumer = not pins and bool(all_pins)  # an overlay / consumer file: judged against the rows of the pins its sibling file defines
        used_all, other_all = pick(pins or all_pins)
        used_all, other_all = used_all[:80], other_all[:40]
        by_kw = False
        if not used_all and not pins and not all_pins and other_all:  # a controller-only file (no TLMM pins, e.g. SGMII Ethernet): the evidence is the peripheral's own rows
            used_all, other_all, by_kw = [{k: v for k, v in r.items() if k != "python_reason"} for r in other_all], [], True
        data_md = ar.rows_markdown(used_all, "Rows matched to this peripheral by keyword (the file has no pins lines)" if by_kw else "Rows used in the file (workbook text)") + "\n" + ar.rows_markdown(other_all, "Related rows left out of the file")
        ev = ar.facts_and_checks(text, spec, known, len(used_all), len(other_all), sibling if consumer else "")
        edits_raw, checklist, nts, failed = [], [], [], None
        if not used_all:
            why = "no workbook row could be matched to this file's pins, so the AI was not asked (it would have had nothing to compare with)"
            notes.append(f"{name}: {why}")
            ev.update(data_md=data_md, guide_md=guide_md, ai_checklist=[])
            out.append({"name": name, "python": text, "ai_copy": None, "edits": [], "diff": "", "marked": [], "accepted": 0, "evidence": ev, "state": "no_rows", "why": why})
            continue
        for piece in ar.chunks(text):
            used, other = pick(ar._pins_in(piece) or all_pins)
            md = data_md if by_kw else ar.rows_markdown(used[:80], "Rows used in the file (workbook text)") + "\n" + ar.rows_markdown(other[:40], "Related rows left out of the file")
            data, why = ar.ask(client, llm_client.LLMError, name, piece, md, guide_md, note, sibling if consumer else "")
            calls += 1
            if data is None:
                failed = why
                break
            edits_raw += [e for e in (data.get("edits") or []) if e not in edits_raw]
            for c in data.get("checklist") or []:
                if isinstance(c, dict) and str(c.get("result")) in ("ok", "problem", "unclear"):
                    checklist.append({"check": str(c.get("check") or "")[:80], "result": c["result"], "detail": str(c.get("detail") or "")[:200]})
            if data.get("notes"):
                nts.append(str(data["notes"]))
        pc = ar.pin_checks(text, used_all)
        for key, label in (("drive", "Every drive-strength equals the number in the row's drive column"), ("function", "Every function name appears in its row"), ("bias", "Every bias equals the row's pull text")):
            if pc[key]["checked"]:
                ev["checks"].append({"ok": not pc[key]["bad"], "label": label,
                                     "detail": f"{pc[key]['checked'] - len(pc[key]['bad'])} of {pc[key]['checked']} pins" + (": " + "; ".join(pc[key]["bad"][:3]) if pc[key]["bad"] else "")})
        for c in checklist:
            c["disputed"] = ar.dispute(c, pc) if c["result"] == "problem" else ""
        ev.update(data_md=data_md, guide_md=guide_md, ai_checklist=checklist)
        if failed is not None:
            notes.append(f"{name}: {failed}")
            out.append({"name": name, "python": text, "ai_copy": None, "edits": [], "diff": "", "marked": [], "accepted": 0, "evidence": ev, "state": "failed", "why": failed})
            continue
        allowed = (pins or all_pins) | ball_names
        new, res = ar.apply_edits(text, edits_raw, allowed, blob, forbidden, used_all)
        acc = sum(1 for e in res if e["accepted"])
        copy = (ar.HEADER.format(name=name, n=acc) + new) if acc else None
        for n in nts:
            notes.append(f"{name}: {n}")
        out.append({"name": name, "python": text, "ai_copy": copy, "edits": res, "diff": ar.diff(text, new) if acc else "", "marked": ar.marked(text, copy) if acc else [], "accepted": acc, "evidence": ev, "state": "reviewed", "why": ""})
    return {"status": "ok", "files": out, "notes": notes, "calls": calls}


def self_test(excel, project, kind=""):
    """Break one property in a copy of a real Python file and see whether the AI review proposes the fix. Nothing is saved."""
    kinds = [kind] if kind in KINDS else list(KINDS)
    for k in kinds:
        for name, text in run_kind(excel, project, k).items():
            b = ar.break_line(text)
            if not b:
                continue
            broken, orig, bl = b
            r = review(excel, project, k, "", True, {name: broken})
            if r["status"] != "ok":
                return {"status": r["status"], "notes": r["notes"], "kind": k}
            f = r["files"][0]
            hit = [e for e in f["edits"] if e["accepted"] and (e["old"] or "").strip() == bl.strip()]
            fixed = any((e["new"] or "").strip() == orig.strip() for e in hit)
            return {"status": "ok", "kind": k, "file": name, "original": orig.strip(), "broken": bl.strip(),
                    "result": "caught" if fixed else "partly" if hit else "missed",
                    "edits": f["edits"], "notes": r["notes"]}
    return {"status": "nothing_found", "notes": ["No generated file has a property line this test can break."], "kind": ""}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--excel", required=True); ap.add_argument("--project", required=True)
    ap.add_argument("--kind", required=True, choices=KINDS); ap.add_argument("--note", default="")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args(argv)
    r = review(a.excel, a.project, a.kind, a.note)
    os.makedirs(a.out_dir, exist_ok=True)
    print(r["status"], *r["notes"], sep="\n  ")
    for f in r["files"]:
        print(f"{f['name']}: {f['accepted']} of {len(f['edits'])} edit(s) accepted")
        if f["ai_copy"]:
            open(os.path.join(a.out_dir, f["name"] + ".ai_corrected"), "w", encoding="utf-8").write(f["ai_copy"])
            print(f["diff"])


if __name__ == "__main__":
    main()
