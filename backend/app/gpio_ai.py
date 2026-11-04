"""
AI role suggestions for GPIO control lines whose name the keyword rules cannot read (e.g. PWDN_B, SHDN_B, PWR_OFF, 1PPS).

The AI is shown, for each such pin, only what the workbook says about it (signal name, interface group, remark, net text) and returns a role from
a fixed list plus a QUOTE.  Python keeps a suggestion only when: the pin is one it sent, the role is on the list, and the quote occurs word for
word in the text it sent.  A kept suggestion is a comment next to the pin ("AI suggestion (not used)"); it never sets a property.
Feature name: gpio_roles (add it to LLM_FEATURES to allow the call).
"""
from __future__ import annotations

import json
import re

from app import llm_client
from app.usb_ai_assist import _squash

FEATURE = "gpio_roles"
ROLES = ["reset", "interrupt", "enable", "power_down", "status_input", "sync_clock", "request_handshake", "wake", "other", "unclear"]
MAX_PINS = 40
PROMPT = (
    "You classify GPIO control lines on an automotive SoC board.  For each pin you get text copied from the hardware workbook.  "
    "Pick ONE role from: " + ", ".join(ROLES) + ".  Use only what the text says; if it does not say, answer 'unclear'.  "
    "Give 'quote': a short phrase copied EXACTLY from that pin's text that supports the role (no quote = the answer is dropped).  "
    "Answer JSON only: {\"pins\":[{\"pin\":\"gpio61\",\"role\":\"...\",\"quote\":\"...\"}]}")


def _why_unavailable() -> str:
    return ("no LLM is configured (set LLM_API_KEY and LLM_DEPLOYMENT in backend/.env)" if not llm_client.is_configured()
            else f"the '{FEATURE}' feature is not enabled in LLM_FEATURES")


def _text(rec) -> str:
    f = rec.fields
    parts = [("signal", f.get("gen5_signal_name")), ("group", f.get("interface_group")), ("remark", f.get("gm_vcu_sw_comments")),
             ("net", f.get("imported_schematic_signal_name"))]
    return " | ".join(f"{k}: {re.sub(chr(10) + '|_x000D_', ' ', str(v))[:220]}" for k, v in parts if v)


def classify(pins, records) -> dict:
    """pins: generator pins with role 'other'.  -> {status, roles: {gpio: {role, quote}}, checked, note, calls}"""
    from app.gpio_generator import _gpio_of
    by_g = {}
    for r in records:
        p, g = _gpio_of(r)
        if g:
            by_g[g] = r
    sent = {}
    for p in pins:
        if p["role"] == "other" and p["gpio"] in by_g and len(sent) < MAX_PINS:
            sent[f"gpio{p['gpio']}"] = _text(by_g[p["gpio"]])
    if not sent:
        return {"status": "none", "roles": {}, "checked": 0, "note": "no line needs a role suggestion", "calls": 0}
    client = llm_client.get_client(FEATURE)
    if client is None:
        return {"status": "unavailable", "roles": {}, "checked": len(sent), "note": _why_unavailable(), "calls": 0}
    try:
        resp = client.chat.completions.create(messages=[{"role": "system", "content": PROMPT},
                                                        {"role": "user", "content": "PINS:\n" + json.dumps([{"pin": k, "text": v} for k, v in sent.items()], indent=1)}],
                                              temperature=0.0, max_tokens=1500)
    except llm_client.LLMError as e:
        return {"status": "error", "roles": {}, "checked": len(sent), "note": str(e), "calls": 1}
    raw = resp.choices[0].message.content or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {"status": "error", "roles": {}, "checked": len(sent), "note": "the AI did not return usable JSON", "calls": 1}
    out, dropped = {}, 0
    for row in data.get("pins") or []:
        if not isinstance(row, dict):
            continue
        pin, role, quote = str(row.get("pin") or "").strip(), str(row.get("role") or "").strip().lower(), str(row.get("quote") or "").strip()
        if pin not in sent or role not in ROLES or role in ("other", "unclear"):
            dropped += 1 if pin in sent else 0
            continue
        if not quote or _squash(quote) not in _squash(sent[pin]):
            dropped += 1
            continue
        out[pin[4:]] = {"role": role, "quote": quote}
    return {"status": "ok", "roles": out, "checked": len(sent), "calls": 1,
            "note": f"{len(out)} suggestion(s) kept, {dropped} dropped (no matching quote or not a usable role)"}
