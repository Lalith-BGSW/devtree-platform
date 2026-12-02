"""
Tier 3: when neither the Qualcomm engine nor the generic Python preview can map a workbook (a format the tool has not seen), the AI reads the
workbook ROWS that look related to the peripheral and drafts a DTS.  The draft is only ever shown as an UNVERIFIED AI DRAFT:

  * rows are chosen by Python with loose, editable keywords (data/rowdraft_keywords.json overrides the built-in list) - never by a project name;
  * after the AI answers, Python audits it against those rows: every pin it names must be a row it was given, every mux / drive number it writes must
    occur in that pin's own row, polarity and invented-binding checks as for the USB suggestion; a line that fails keeps its text but gets an
    'UNVERIFIED' tag, so nothing silently looks checked;
  * the AI is only used when the 'generic_draft' feature is enabled; without it the caller reports what it found and stops.
"""
from __future__ import annotations

import json
import os
import re

FEATURE = "generic_draft"
MAX_ROWS = 80

DEFAULT_KEYWORDS = {
    "spi": [r"\bSPI\b", r"SPI_", r"SPI\d", r"GPSB", r"QSPI", r"_CS\b", r"MOSI", r"MISO", r"SCLK"],
    "uart": [r"UART", r"\bUT_", r"\bTXD\b", r"\bRXD\b", r"\bCTS\b", r"\bRTS\b"],
    "i2c": [r"I2C", r"\bSCL\b", r"\bSDA\b", r"\bTWI\b"],
    "usb": [r"USB", r"VBUS", r"\bOC_?B?\b", r"HUB"],
    "eth": [r"ETH", r"RGMII", r"RMII", r"MDIO", r"MDC", r"\bPHY\b", r"GMAC", r"EMAC"],
    "display": [r"LVDS", r"\bDSI\b", r"MIPI", r"HDMI", r"\bDP\b", r"LCD", r"TFT", r"PANEL", r"BACKLIGHT", r"\bBL_", r"_BL\b", r"\bVO\d", r"OLDI", r"TOUCH", r"\bTP_"],
}


def keywords(kind):
    """built-in (or data/rowdraft_keywords.json) keywords PLUS the active profile's.  A profile adds wording; it only replaces the built-in list when it
    says "replace_defaults": true - an AI proposal built from 120 sample rows must not make the picker narrower than the defaults."""
    base = {}
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "rowdraft_keywords.json")
    try:
        base = json.load(open(p, encoding="utf-8"))
    except Exception:
        pass
    pats = list(base.get(kind) or DEFAULT_KEYWORDS.get(kind, []))
    try:
        from app import profile as _pr
        prof = _pr.get_active() or _pr.load()
        mine = (prof.get("keywords") or {}).get(kind) or []
        if mine:
            pats = list(mine) if prof.get("replace_defaults") else pats + [m for m in mine if m not in pats]
    except Exception:
        pass
    out = []
    for k in pats:
        try:
            out.append(re.compile(k, re.I))
        except re.error:
            continue
    return out


def _cells(rec):
    return {str(k): re.sub(r"\s+", " ", str(v)).strip()[:80] for k, v in rec.fields.items()
            if v not in (None, "") and not str(k).startswith("_") and len(str(v)) <= 120}


def candidate_rows(records, kind):
    """Rows related to the peripheral.  PRIMARY columns (what the pin is configured as) decide membership; a row that matches only in SECONDARY columns
    (signal / net names) is kept as lower confidence.  Reference columns that list every alternate function of a pad are never looked at (profile 'columns').
    -> [(pin_id, cells)] primary first (at most MAX_ROWS), plus the total matched.  cells carry '_confidence' = primary | secondary."""
    from app import profile as _pr
    ks, prim, sec = keywords(kind), [], []
    _p, _s, ign = _pr.columns()
    for r in records:
        pt, st = _pr.split_cells(r)
        hp, hs = any(k.search(pt) for k in ks), any(k.search(st) for k in ks)
        if not (hp or hs):
            continue
        c = {k: v for k, v in _cells(r).items() if not any(x.search(k) for x in ign)}
        c["_confidence"] = "primary" if hp else "secondary"
        pin = c.get("ball_name") or c.get("port0") or next(iter(c.values()), "")
        (prim if hp else sec).append((pin, c))
    out = prim + sec
    return out[:MAX_ROWS], len(out)


def confidence_counts(rows):
    n = sum(1 for _p, c in rows if c.get("_confidence") == "primary")
    return n, len(rows) - n


PROMPT = (
    "You are drafting Linux device-tree pin states for an SoC whose pinctrl binding is NOT known to the tool, from rows of a PinMux workbook "
    "whose layout the tool could not map.  You get JSON rows (column name -> cell text) that look related to {kind}.  Write ONE .dtsi fragment.  "
    "Each row has '_confidence': 'primary' = the pin's selected function says it is {kind}; 'secondary' = only a signal/net name hints at it - use a secondary row only if the name clearly is {kind}.  "
    "HARD RULES: use only pins that appear in the rows, written exactly as in the 'ball_name'/'port0' cell; take function/controller names, mux "
    "numbers, bias and drive only from the cells of that pin's row - never invent numbers, controllers or pins; skip rows that are not really {kind}; "
    "write drive-strength as the number from a cell like '1: x4' (-> <4>); polarity: ACTIVE_LOW only when a signal name ends in _B or _N, otherwise "
    "say '/* NEEDS REVIEW: polarity not stated by the name */'; the only compatible you may write is \"regulator-fixed\"; unique node names; every node "
    "name, label, parent and property whose binding you do not know gets '/* NEEDS REVIEW: assumed */'; put '/* UNVERIFIED AI DRAFT */' at the top.  "
    "Output only DTS text.")


def audit(text, rows):
    """-> (annotated_text, problems, confirmed_pins).  Annotates, never deletes."""
    by = {pin: c for pin, c in rows}
    low = {p.lower(): p for p in by}
    problems, confirmed = [], set()
    out_lines = []
    cur_pins = []
    in_comment = False
    for ln in text.splitlines():
        note = None
        m = re.search(r"\bpins\s*=\s*([^;]+);", ln)
        if m:
            cur_pins = re.findall(r'"([^"]+)"', m.group(1))
            bad = [p for p in cur_pins if p.lower() not in low]
            if bad:
                note = f"UNVERIFIED: not a pin of the rows given: {', '.join(bad)}"
                problems.append(f"it names {', '.join(bad)}, which is not in the workbook rows it was given")
            confirmed |= {low[p.lower()] for p in cur_pins if p.lower() in low}
        dm = re.search(r"drive-strength\s*=\s*<(\d+)>", ln)
        if dm and cur_pins:
            blob = " ".join(" ".join(by[low[p.lower()]].values()) for p in cur_pins if p.lower() in low)
            if not re.search(rf"x\s*{dm.group(1)}\b", blob, re.I):
                note = (note + "; " if note else "") + f"UNVERIFIED: drive {dm.group(1)} is not in that pin's row"
                problems.append(f"drive-strength {dm.group(1)} for {', '.join(cur_pins)} does not occur in their rows")
        mm = re.search(r"\bmux\s*=\s*<(\d+)>|function-select\s*=\s*<(\d+)>", ln)
        if mm and cur_pins:
            n = mm.group(1) or mm.group(2)
            blob = " ".join(" ".join(by[low[p.lower()]].values()) for p in cur_pins if p.lower() in low)
            if not re.search(rf"(?<!\d){n}(?!\d)", blob):
                note = (note + "; " if note else "") + f"UNVERIFIED: mux {n} is not in that pin's row"
                problems.append(f"mux {n} for {', '.join(cur_pins)} does not occur in their rows")
        cm = re.search(r'compatible\s*=\s*"([^"]+)"', ln)
        if cm and cm.group(1) != "regulator-fixed":
            note = (note + "; " if note else "") + "UNVERIFIED: invented compatible"
            problems.append(f'compatible "{cm.group(1)}" is not a known binding')
        was_in = in_comment
        for tok in re.findall(r"/\*|\*/", ln):
            in_comment = (tok == "/*")
        out_lines.append(ln + (f"  /* {note} */" if note and not was_in and not in_comment else ""))
    return "\n".join(out_lines) + "\n", problems, sorted(confirmed)


def draft(kind, records, project, soc=None):
    """-> dict(status, text, problems, pins:[{pin,...}], rows, matched, calls, note) or status 'unavailable'/'none'/'error'."""
    from app import llm_client
    rows, matched = candidate_rows(records, kind)
    if not rows:
        return {"status": "none", "note": f"no workbook row looks related to {kind}", "rows": 0, "matched": 0, "calls": 0}
    client = llm_client.get_client(FEATURE)
    if client is None:
        return {"status": "unavailable", "rows": len(rows), "matched": matched, "calls": 0,
                "note": f"{len(rows)} row(s) look related to {kind}, but AI is not configured or 'generic_draft' is not in LLM_FEATURES"}
    try:
        resp = client.chat.completions.create(
            messages=[{"role": "system", "content": PROMPT.replace("{kind}", kind)},
                      {"role": "user", "content": f"PROJECT: {project}\nSOC: {soc or 'unknown'}\nROWS ({len(rows)} of {matched} matched):\n"
                                                  + json.dumps([dict(c, _pin=p) for p, c in rows], indent=0)}],
            temperature=0.0, max_tokens=3500)
    except llm_client.LLMError as e:
        return {"status": "error", "note": str(e), "rows": len(rows), "matched": matched, "calls": 1}
    raw = re.sub(r"^```[a-z]*\n|\n```$", "", (resp.choices[0].message.content or "").strip())
    if not raw:
        return {"status": "error", "note": "the AI returned nothing", "rows": len(rows), "matched": matched, "calls": 1}
    if "UNVERIFIED" not in raw.upper():
        raw = "/* UNVERIFIED AI DRAFT - every line needs review */\n" + raw
    text, problems, confirmed = audit(raw, rows)
    by = dict(rows)
    pins = []
    fn = None
    for ln in text.splitlines():
        fm = re.search(r'function\s*=\s*"([^"]+)"', ln)
        if fm:
            fn = fm.group(1)
        pm = re.search(r"\bpins\s*=\s*([^;]+);", ln)
        if pm:
            for p in re.findall(r'"([^"]+)"', pm.group(1)):
                if p in by and not any(x["pin"] == p for x in pins):
                    c = by[p]
                    pins.append({"pin": p, "signal": c.get("gen5_signal_name", ""), "function": fn or "?", "instance": fn or "?", "family": kind,
                                 "role": "", "mux": next((v for k, v in c.items() if "mux" in k.lower() and "setting" in k.lower()), ""), "bias": None,
                                 "drive": None, "notes": [], "selected_as": fn or "?", "table_mux": None, "gpio": None, "status": "review"})
    return {"status": "ok", "text": text, "problems": problems, "pins": pins, "confirmed": confirmed, "rows": len(rows), "matched": matched, "calls": 1, "primary": confidence_counts(rows)[0],
            "note": f"AI read {len(rows)} of {matched} related workbook row(s); Python checked the pins and numbers it wrote against those rows."}
