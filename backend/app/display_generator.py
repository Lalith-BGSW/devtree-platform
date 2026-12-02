"""
Display peripheral: which pins belong to the display, and what each one is for - decided only by the profile's editable rules (app/profile.py), never by
a project name.  Three groups come out:

  controls   plain GPIO control lines (backlight / reset / interrupt / detect / enable / fault / standby) and display function pins (e.g. a PWM mux)
             -> pin states (verified Qualcomm &tlmm path for TLMM-numbered pins, UNVERIFIED generic &pinctrl preview for the others)
  dedicated  pads that carry LVDS / DSI / DP lanes: not pinctrl, listed so nothing is silently lost
  elsewhere  display-related pins already written by another tab (an I2C bus of the panel / touch controller)

What is NOT in the workbook and therefore never generated: panel timings, lane mapping, panel / bridge compatibles, power sequencing.
"""
from __future__ import annotations

import re

from app import generic_pinmux as gp
from app import profile as pr


def _name(r):
    return gp._one(r.fields.get("ball_name") or r.fields.get("port0") or r.fields.get("pinmuxed_name"))


def classify_role(text: str, profile: dict):
    for rule in (profile.get("display") or {}).get("roles") or []:
        try:
            if re.search(rule["pattern"], text, re.I):
                return rule["role"], rule["pattern"]
        except re.error:
            continue
    return "other", None


def select(records, profile, gpio_of, text_of=None):
    d = profile.get("display") or {}
    scope = [re.compile(x, re.I) for x in d.get("scope") or []]
    ded = [re.compile(x, re.I) for x in d.get("dedicated") or []]
    ign = [re.compile(x, re.I) for x in d.get("ignore") or []]
    controls, dedicated, elsewhere, seen = [], [], [], set()
    for r in records:
        f = r.fields
        name = _name(r)
        if not name or name in seen:
            continue
        text = pr.record_text(r, text_of)
        sig = gp._one(f.get("gen5_signal_name"))
        # scope looks at the pin's own words only (pin name, signal, selected function): a net trace can run through half the board
        own = " ".join([name, sig, gp._one(f.get("selected_interface")), gp._one(f.get("pinmuxed_name"))])
        if not any(x.search(own) for x in scope) or any(x.search(name) or x.search(sig) for x in ign):
            continue
        seen.add(name)
        inst = gp._one(f.get("selected_interface"))
        gpio_like = (not inst) or inst.upper().startswith("GPIO") or inst.upper().startswith("WUP_GPIO")
        # a bus pad of the panel / bridge / touch controller is written by the I2C / SPI / UART tab. Qualcomm names ("I2C_QUP0_SE0") and Telechips names
        # ("I2C_03") both count: the family prefix may be followed by a digit, underscore or dash
        if gp._family(inst)[0] or re.search(r"(?<![A-Za-z])(I2C|SPI|UART)(?![A-Za-z])", inst, re.I) or re.match(r"(I2C|SPI|UART)[_-]", name, re.I):
            elsewhere.append({"pin": name, "signal": sig, "where": inst})
            continue
        if any(x.search(name + " " + sig + " " + inst) for x in ded) and not (gpio_of(r)[1] or name.upper().startswith("GPIO")):
            dedicated.append({"pin": name, "signal": sig})
            continue
        ptxt, _stxt = pr.split_cells(r)
        conf = "primary" if any(x.search(ptxt + " " + name) for x in scope) else "secondary"
        role, why = classify_role(sig + " " + text, profile)
        controls.append({"rec": r, "pin": name, "signal": sig, "role": role, "rule": why, "function": "gpio" if gpio_like else inst, "confidence": conf,
                         "tlmm": gpio_of(r)[1], "direction": gp._word(f.get("direction"))})
    return {"controls": controls, "dedicated": dedicated, "elsewhere": elsewhere}
