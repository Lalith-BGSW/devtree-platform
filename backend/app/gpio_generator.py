"""
GPIO-control engine - the pins that are plain GPIO (reset, interrupt, enable, status lines), as TLMM pin states.

Which pins?  Only those whose SELECTED function is plain "GPIO" (selected_interface).  Python decides everything that goes into the file:
the pin, `function = "gpio"`, drive strength, bias, and the direction from the workbook's Direction column.  The role of a line (reset /
interrupt / enable / status / strap) is read from the signal name by fixed keyword rules; it only adds a comment (a consumer hint such as
`reset-gpios = <&tlmm 13 GPIO_ACTIVE_LOW>`) and checks that the direction makes sense for that role.  AI may suggest a role for a line the
keywords cannot read (app/gpio_ai.py); an AI role is shown as a suggestion and is never used to write a property.

An OUTPUT line gets its boot level only from the workbook's ResetValue, flagged for review (same rule as the other engines).  Boot straps,
lines the USB engine owns (VBUS / USB) and unused pins are listed, not generated.
"""
from __future__ import annotations

import re

from app import pin_hints
from app.generators.dts_generator import _first_pin_identifier, _to_dts_pin_name, derive_pin_config

ROLES = ["reset", "interrupt", "enable", "status", "wake", "strap", "other"]
_TOK = {
    "strap": {"MD", "BOOTCFG", "BOOT", "STRAP", "CFG"},
    "reset": {"RST", "RESET", "RSTN", "PERST", "NRST", "RSTB"},
    "interrupt": {"INT", "IRQ", "INTB", "INTN", "ALERT"},
    "enable": {"EN", "ENABLE", "PWREN", "ON", "PWRON", "OE"},
    "wake": {"WAKE", "WUP", "WAKEUP"},
    "status": {"LOCK", "PASS", "LFLT", "ERR", "FAULT", "PGOOD", "PG", "DET", "STATUS", "BWS", "READY", "GOOD", "FLT", "LOCKED"},
}
_ORDER = ["strap", "reset", "interrupt", "wake", "enable", "status"]
_NEED_DIR = {"reset": "out", "enable": "out", "interrupt": "in", "status": "in", "wake": "in"}


def _gpio_of(rec):
    pid = _first_pin_identifier(rec.fields)
    pin = _to_dts_pin_name(pid) if pid else None
    m = re.fullmatch(r"gpio(\d+)", pin or "")
    return pin, (m.group(1) if m else None)


def _one(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().replace("*/", "* /")


def _signal(f: dict) -> str:
    return _one(f.get("gen5_signal_name") or "")


def _tokens(sig: str):
    tail = (sig.split(":")[-1] if sig else "").upper()
    toks = [t for t in re.split(r"[^A-Z0-9]+", tail) if t]
    split = []
    for t in toks:
        m = re.fullmatch(r"(MD|CFG)(\d+)", t)
        split += [m.group(1)] if m else [t]
    return toks, split


def role_of(sig: str):
    """-> (role, active_low) from the signal name; ('other', None) when no keyword matches."""
    toks, split = _tokens(sig)
    up = (sig or "").upper()
    if "BOOTCFG" in up:
        return "strap", None
    for role in _ORDER:
        if any(t in _TOK[role] for t in toks + split):
            low = bool(toks) and (toks[-1] in ("B", "N") or toks[-1].endswith("RSTN") or up.endswith("#"))
            return role, (True if (low and role in ("reset", "enable", "interrupt")) else None)    # a missing _B does not prove active high
    return "other", None


def _direction(f: dict):
    raw = str(f.get("direction") or "")
    if re.search(r"\bOUT\b", raw, re.I):
        return "out"
    if re.search(r"\bIN\b", raw, re.I):
        return "in"
    return None


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def _hint(role, low, gpio):
    pol = "GPIO_ACTIVE_LOW" if low else "GPIO_ACTIVE_HIGH"
    return {"reset": f"reset-gpios = <&tlmm {gpio} {pol}>",
            "enable": f"enable-gpios = <&tlmm {gpio} {pol}>",
            "interrupt": f"interrupts-extended = <&tlmm {gpio} IRQ_TYPE_xxx>  (edge / level type is not in the workbook)",
            "wake": f"wakeup-source / interrupts-extended = <&tlmm {gpio} IRQ_TYPE_xxx>",
            "status": f"gpios = <&tlmm {gpio} GPIO_ACTIVE_HIGH>  (an input the driver reads)"}.get(role)


def _node(label, pin, d, direction, role, low, notes, level_line, ai_note):
    L = [f"\t{label}: {label} {{", "\t\tmux {", f'\t\t\tpins = "{pin}";', '\t\t\tfunction = "gpio";', "\t\t};", "\t\tconfig {", f'\t\t\tpins = "{pin}";']
    for n in notes:
        L.append(f"\t\t\t/* decided: {n[9:]} */" if n.startswith("DECIDED: ") else f"\t\t\t/* NEEDS REVIEW: {n} */")
    L.append(f"\t\t\tdrive-strength = <{d.drive_strength}>;" if d and d.drive_strength is not None and not d.drive_strength_needs_review
             else "\t\t\t/* NEEDS REVIEW: drive-strength not determined from Excel */")
    if direction == "in":
        L.append("\t\t\tinput-enable;")
    elif direction == "out":
        L.append("\t\t\t" + level_line)
    else:
        L.append("\t\t\t/* NEEDS REVIEW: direction (input or output) is not in the workbook */")
    L.append(f"\t\t\t{d.bias_directive};" if d and d.bias_directive and not d.bias_needs_review else "\t\t\t/* NEEDS REVIEW: bias not determined from Excel */")
    if ai_note:
        L.append(f"\t\t\t/* AI suggestion (not used): {ai_note} */")
    L += ["\t\t};", "\t};"]
    return "\n".join(L)


def generate(records, soc, project, exclude_pins=(), include_pins=(), ai_roles=None) -> dict:
    """ai_roles: {gpio: {role, quote}} from gpio_ai.classify - shown as suggestions only."""
    items, left_out, nodes, pins_out, used = [], [], [], [], set()
    exc = {re.sub(r"\D", "", str(p)) for p in exclude_pins}
    inc = {re.sub(r"\D", "", str(p)) for p in include_pins}
    ai_roles = ai_roles or {}

    def item(kind, text):
        items.append({"kind": kind, "text": text})

    for r in records:
        f = r.fields
        sel = _one(f.get("selected_interface"))
        pin, g = _gpio_of(r)
        wup = bool(re.fullmatch(r"WUP_GPIO(\s*,\s*PDC)?", sel.upper()))
        is_gpio = sel.upper() == "GPIO" or wup
        if not (is_gpio or (g and g in inc)):
            continue
        sig = _signal(f)
        if g is None:
            left_out.append({"pin": pin or _one(f.get("pinmuxed_name")) or "(no pin)", "signal": sig, "gpio": None, "reason": "no TLMM GPIO number (a different pin controller, e.g. the safety island) - not generated"})
            continue
        if g in exc:
            left_out.append({"pin": pin, "signal": sig, "gpio": g, "reason": "excluded by you"})
            continue
        up = sig.upper()
        role, low = role_of(sig)
        if role == "strap":
            left_out.append({"pin": pin, "signal": sig, "gpio": g, "reason": "boot-configuration strap: read by the SoC at reset, Linux does not drive it - not generated"})
            continue
        if re.search(r"\bVBUS\b|\bUSB", up) and g not in inc:
            left_out.append({"pin": pin, "signal": sig, "gpio": g, "reason": "a USB control line - written by the USB engine, not repeated here (add it with include pins if you want it here)"})
            continue
        if not sig and re.search(r"unused", _one(f.get("interface_group")), re.I) and g not in inc:
            left_out.append({"pin": pin, "signal": "", "gpio": g, "reason": "no signal name and the interface group is 'Unused' - not generated"})
            continue
        if g in used:
            continue
        used.add(g)
        d = derive_pin_config(r)
        direction = _direction(f)
        notes, extra_ai = [], None
        want = _NEED_DIR.get(role)
        if want and direction and direction != want:
            notes.append(f"the signal name says {role} ({'output' if want == 'out' else 'input'} expected) but the workbook Direction is {direction.upper()} - the workbook was followed, check which is right")
        if role == "other":
            ai = ai_roles.get(g)
            if ai:
                extra_ai = f"role '{ai['role']}' - \"{ai.get('quote', '')[:60]}\""
            notes.append("the signal name does not say what this line does (reset / interrupt / enable / status) - no consumer hint written")
        h = _hint(role, low, g)
        if wup:
            notes.append(f"DECIDED: selected as '{sel}' - a GPIO that can wake the system; written as the plain GPIO state, the wake-up (PDC) interrupt mapping is not generated")
        elif role in ("reset", "enable", "interrupt") and low is None:
            notes.append("polarity (active high or low) is not in the signal name - the hint assumes active high; check the schematic")
        if h:
            notes.append(f"DECIDED: role '{role}' from the signal name; consumer hint (not generated): {h}")
        level_line = pin_hints.output_level_line(f)
        if direction == "out":
            ev = pin_hints.level_evidence(_one(f.get("imported_schematic_signal_name")), _one(f.get("gm_vcu_sw_comments")), low if role in ("reset", "enable") else None, _one(f.get("resetvalue")))
            if ev:
                notes.append(f"boot level evidence: {ev}")
        label = _slug(re.sub(r"[:]", "_", sig.split(",")[0])) if sig else f"gpio{g}_ctrl"
        base = label or f"gpio{g}_ctrl"
        label, k = base, 1
        while label in {p["label"] for p in pins_out}:
            k += 1
            label = f"{base}_{k}"
        nodes.append(_node(label, pin, d, direction, role, low, notes, level_line, extra_ai))
        pins_out.append({"pin": pin, "gpio": g, "label": label, "function": "gpio", "signal": sig, "role": role, "active_low": low,
                         "direction": direction, "group": _one(f.get("interface_group")), "selected_as": sel,
                         "drive": d.drive_strength if d and not d.drive_strength_needs_review else None,
                         "bias": d.bias_directive if d and not d.bias_needs_review else None,
                         "ai_role": (ai_roles.get(g) or {}).get("role") if role == "other" else None,
                         "hint": h})
    roles = {x: sum(1 for p in pins_out if p["role"] == x) for x in ROLES}
    if roles["other"]:
        item("decision", f"{roles['other']} GPIO line(s) have a signal name that does not say their role: " + ", ".join(p["pin"] for p in pins_out if p["role"] == "other")[:140] + ". The pin state is written; what the line does is for you to say.")
    conflicts = [p["pin"] for p in pins_out if _NEED_DIR.get(p["role"]) and p["direction"] and p["direction"] != _NEED_DIR[p["role"]]]
    if conflicts:
        item("decision", f"{len(conflicts)} GPIO line(s) have a signal name that contradicts the workbook direction: " + ", ".join(conflicts[:8]) + ". The workbook was followed.")
    if not nodes:
        item("info", "No pin in this project has plain GPIO selected, so no GPIO control state was generated.")
    text = ("&tlmm {\n" + "\n\n".join(nodes) + "\n};") if nodes else ""
    return {"text": text, "pins": pins_out, "left_out": left_out, "items": items, "roles": roles, "review_lines": text.count("NEEDS REVIEW"),
            "labels": [p["label"] for p in pins_out]}


# ------------------------------------------------------------------------------------------- independent verification
def verify_text(text, records, exclude_pins=(), include_pins=()) -> dict:
    """Reads the finished text again, without the generator's data, and compares each state with the workbook."""
    wrong, ambiguous, unverifiable, ok = [], [], [], 0
    by_g = {}
    for r in records:
        pin, g = _gpio_of(r)
        if g:
            by_g[g] = r
    seen = {}
    for m in re.finditer(r"\n\t(\w+): \w+ \{\n\t\tmux \{\n\t\t\tpins = \"(gpio\d+)\";\n\t\t\tfunction = \"([^\"]+)\";\n\t\t\};\n\t\tconfig \{(.*?)\n\t\t\};\n\t\};", "\n" + text.replace("\r\n", "\n"), re.S):
        label, pin, fn, body = m.groups()
        g = pin[4:]
        seen.setdefault(g, []).append(label)
        r = by_g.get(g)
        if r is None:
            wrong.append(f"{label}: {pin} is not in the workbook")
            continue
        sel = _one(r.fields.get("selected_interface"))
        if not re.fullmatch(r"(?i)GPIO|WUP_GPIO(\s*,\s*PDC)?", sel) and g not in {re.sub(r"\D", "", str(p)) for p in include_pins}:
            wrong.append(f"{label}: {pin} is selected as '{sel}' in the workbook, not plain GPIO")
            continue
        if fn != "gpio":
            wrong.append(f"{label}: function is '{fn}', a GPIO control pin must be 'gpio'")
        want = _direction(r.fields)
        has_in, has_out = "input-enable;" in body, bool(re.search(r"\n\t\t\t(output-(high|low));", body))
        if want == "in" and not has_in:
            wrong.append(f"{label}: workbook Direction is IN but the state has no input-enable")
        elif want == "out" and has_in:
            wrong.append(f"{label}: workbook Direction is OUT but the state sets input-enable")
        elif want == "out" and not has_out and "NEEDS REVIEW: output pin" not in body:
            ambiguous.append(f"{label}: output with no boot level and no review note")
        elif want is None:
            unverifiable.append(f"{label}: the workbook has no Direction for {pin}")
        d = derive_pin_config(r)
        if d and d.bias_directive and not d.bias_needs_review and f"\t\t\t{d.bias_directive};" not in body:
            wrong.append(f"{label}: workbook bias is {d.bias_directive} but the state differs")
        if d and d.drive_strength is not None and not d.drive_strength_needs_review and f"drive-strength = <{d.drive_strength}>;" not in body:
            wrong.append(f"{label}: workbook drive strength is {d.drive_strength} but the state differs")
        ok += 1
    for g, labs in seen.items():
        if len(labs) > 1:
            wrong.append(f"gpio{g} is defined {len(labs)} times ({', '.join(labs)})")
    names = [x for v in seen.values() for x in v]
    for n in {x for x in names if names.count(x) > 1}:
        wrong.append(f"label {n} is used twice")
    return {"wrong": wrong, "ambiguous": ambiguous, "unverifiable": unverifiable, "ok": ok}
