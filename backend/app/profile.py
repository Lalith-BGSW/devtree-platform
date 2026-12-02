"""
Profile layer: the small, editable JSON that says how THIS kind of workbook words things, so a new project (or a new column layout) is handled by
data and not by a code change.

A profile holds only things that are safe to be wrong about because Python validates them against the real workbook before use:

  keywords[kind]   regexes that pick workbook rows related to spi / uart / i2c / usb / eth / display (feeds the tier-3 AI draft)
  families[kind]   controller-name prefixes of the generic preview (e.g. spi -> ["GPSB"])
  display.scope    regexes (on signal / net / remark text) that make a pin display related
  display.dedicated regexes of dedicated pads that are NOT pinctrl (LVDS / DSI / DP lanes)
  display.roles    [{"role", "pattern"}] in priority order - first match names the pin's role
  columns          documentation only: which workbook headers carry which meaning (the reader maps these itself)

Files: backend/data/profiles/<slug>.json (looked up by project, then SoC, then "default").  A profile proposed by the AI has confirmed=false until a person
confirms it in the tool; Python never relies on an unconfirmed profile for anything but the UNVERIFIED drafts.
"""
from __future__ import annotations

import copy
import json
import threading
import os
import re

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "profiles")
FEATURE = "generic_draft"

DEFAULT = {
    "version": 1, "name": "default", "confirmed": True, "soc": "",
    # primary = what the pin IS configured as (decides membership); secondary = what it is USED for (signal / net names: lower confidence);
    # ignore = field-name regexes of reference / alternate-function columns that list every possible function of the pad (never used for picking)
    "columns": {"primary": ["selected_interface", "pinmuxed_name", "interface_group", "function_select"],
                "secondary": ["gen5_signal_name", "imported_schematic_signal_name"],
                "ignore": [r"^interfaces?$", r"^instance\d*$", r"^port\d*$", r"^tcc_", r"reference", r"shdw\d*$", r"^sip_", r"^pinmux_exists$"]},
    "keywords": {},
    "families": {"spi": ["GPSB"], "uart": ["UART"], "i2c": ["I2C"]},
    "display": {
        # a name part is a run of letters: (?<![A-Za-z]) / (?![A-Za-z]) are used instead of \\b because "_" counts as a word character ("CPU_TP_CTRL")
        "scope": [r"LVDS", r"OLDI", r"(?<![A-Za-z])DSI(?![A-Za-z])", r"MIPI", r"HDMI", r"DISPLAYPORT", r"(?<![A-Za-z])DP\d?_(TX|AUX|HPD|PHY)", r"DP_?PHY", r"DISP", r"LCD", r"TFT", r"PANEL",
                  r"BACKLIGHT", r"(?<![A-Za-z])BL(?![A-Za-z])", r"(?<![A-Za-z])VO\d", r"TOUCH", r"(?<![A-Za-z])TP(?![A-Za-z])", r"(?<![A-Za-z])TSC(?![A-Za-z])"],
        "dedicated": [r"OLDI", r"LVDS", r"(?<![A-Za-z])DSI", r"MIPI", r"DP_?PHY", r"(?<![A-Za-z])DP\d?_(TX|AUX|HPD)", r"HDMI_(TX|CK|D)"],
        "ignore": [r"VDD", r"VSS", r"GND", r"^PWR"],
        "roles": [
            {"role": "backlight", "pattern": r"(?<![A-Za-z])BL_?(EN|PWM|ON)(?![A-Za-z])|BACKLIGHT"},
            {"role": "fault", "pattern": r"FAULT|(?<![A-Za-z])FLT(?![A-Za-z])|(?<![A-Za-z])ERR(?![A-Za-z])"},
            {"role": "reset", "pattern": r"RST|RESET"},
            {"role": "interrupt", "pattern": r"(?<![A-Za-z])INT(?![A-Za-z])|IRQ|ATTN"},
            {"role": "detect", "pattern": r"(?<![A-Za-z])DET(?![A-Za-z])|HPD|PRESENT"},
            {"role": "standby", "pattern": r"STB|STBY|STANDBY|SLEEP|PWDN|SHDN"},
            {"role": "enable", "pattern": r"(?<![A-Za-z])EN(?![A-Za-z])|ENABLE|PWR_ON"},
            {"role": "test", "pattern": r"BIST|TEST"},
            {"role": "status", "pattern": r"LOCK|STATUS|PGOOD|(?<![A-Za-z])PG(?![A-Za-z])|(?<![A-Za-z])RDY(?![A-Za-z])"},
        ],
    },
}


def slug(s) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", str(s or "")).strip("-").lower()


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def path_for(name) -> str:
    return os.path.join(DIR, slug(name) + ".json")


def load(project=None, soc=None) -> dict:
    """project profile, else SoC profile, else the default.  Always returns a complete profile; 'source' says which file it came from."""
    for n in (project, soc):
        if n and os.path.isfile(path_for(n)):
            try:
                p = _merge(DEFAULT, json.load(open(path_for(n), encoding="utf-8")))
                p["source"] = os.path.basename(path_for(n))
                return p
            except Exception:
                continue
    p = copy.deepcopy(DEFAULT)
    p["source"] = "built-in default"
    return p


def save(profile: dict, name=None) -> str:
    os.makedirs(DIR, exist_ok=True)
    name = name or profile.get("name")
    if not slug(name):
        raise ValueError("a profile needs a name")
    pr = {k: v for k, v in profile.items() if k != "source"}
    with open(path_for(name), "w", encoding="utf-8") as fh:
        json.dump(pr, fh, indent=2)
    return path_for(name)


_local = threading.local()      # the server answers requests on several threads: a run's profile must not leak into another run


def get_active():
    return getattr(_local, "profile", None)


def set_active(profile):
    _local.profile = profile
    return profile


def activate(project=None, soc=None):
    """the tools call this once per run so that the row picker and the generic preview use the project's own profile."""
    return set_active(load(project, soc))


def keywords(kind, profile=None):
    """compiled keyword list for the tier-3 row picker: profile first, then the data/rowdraft_keywords.json override, then None (caller's default)."""
    p = profile or get_active() or load()
    ks = (p.get("keywords") or {}).get(kind)
    return [re.compile(k, re.I) for k in ks] if ks else None


def _compile(pat):
    try:
        return re.compile(pat, re.I), None
    except re.error as e:
        return None, str(e)


def record_text(rec, text_of=None) -> str:
    """all the words a rule may look at: the signal, net trace, remark - whatever the workbook has under any column."""
    if text_of:
        try:
            return str(text_of(rec))
        except Exception:
            pass
    return " | ".join(str(v) for k, v in rec.fields.items() if v not in (None, "") and not str(k).startswith("_"))


def problems(profile) -> list:
    """Shape and regex problems that would make a profile unusable (a hand-edited one may have any of them).  [] = usable."""
    out = []
    def strlist(v, label):
        if v is None:
            return
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            out.append(f"{label} must be a list of text values")
            return
        if label.endswith("ignore") or label.startswith("display.") or label.startswith("keywords."):
            for x in v:
                if _compile(x)[1]:
                    out.append(f"{label}: invalid pattern {x!r} ({_compile(x)[1]})")
    for k in ("columns", "keywords", "families", "display"):
        if profile.get(k) is not None and not isinstance(profile.get(k), dict):
            out.append(f"{k} must be an object")
            return out
    for g, v in (profile.get("columns") or {}).items():
        strlist(v, f"columns.{g}")
    for g, v in (profile.get("keywords") or {}).items():
        strlist(v, f"keywords.{g}")
    d = profile.get("display") or {}
    for g in ("scope", "dedicated", "ignore"):
        strlist(d.get(g), f"display.{g}")
    roles = d.get("roles")
    if roles is not None:
        if not isinstance(roles, list):
            out.append("display.roles must be a list")
        else:
            for r in roles:
                if not (isinstance(r, dict) and isinstance(r.get("role"), str) and isinstance(r.get("pattern"), str)):
                    out.append(f"display.roles: every entry needs text 'role' and 'pattern' (got {r!r})")
                elif _compile(r["pattern"])[1]:
                    out.append(f"display.roles[{r['role']}]: invalid pattern {r['pattern']!r} ({_compile(r['pattern'])[1]})")
    return out


def columns(profile=None):
    """-> (primary, secondary, ignore_regexes) of the active profile."""
    p = profile or get_active() or load()
    c = p.get("columns") or {}
    ign = []
    for x in c.get("ignore") or []:
        try:
            ign.append(re.compile(x, re.I))
        except re.error:
            pass
    return list(c.get("primary") or []), list(c.get("secondary") or []), ign


def split_cells(rec, profile=None):
    """-> (primary_text, secondary_text) of one record.  If the workbook has none of the profile's primary or secondary columns (a new layout),
    every column that is not on the ignore list counts as secondary, so nothing is lost - it is only reported as lower confidence."""
    prim, sec, ign = columns(profile)
    f = {str(k): v for k, v in rec.fields.items() if v not in (None, "") and not str(k).startswith("_")}
    live = {k: v for k, v in f.items() if not any(x.search(k) for x in ign)}
    pt = " ".join(str(live[k]) for k in prim if k in live)
    st = " ".join(str(live[k]) for k in sec if k in live)
    if not pt and not st:
        st = " ".join(str(v) for v in live.values())
    return pt, st


def column_report(records, limit=40):
    """per column: how many rows have it filled and three sample values - what a person (or the AI) needs to say which column is primary."""
    seen = {}
    for r in records:
        for k, v in r.fields.items():
            if v in (None, "") or str(k).startswith("_"):
                continue
            e = seen.setdefault(str(k), {"filled": 0, "samples": []})
            e["filled"] += 1
            sv = re.sub(r"\s+", " ", str(v))[:30]
            if len(e["samples"]) < 3 and sv not in e["samples"]:
                e["samples"].append(sv)
    return [dict(column=k, **v) for k, v in sorted(seen.items(), key=lambda kv: -kv[1]["filled"])][:limit]


def validate(profile: dict, records, text_of=None) -> dict:
    """Checks the profile against the real rows.  -> {errors, warnings, matches:{rule: n}, sample:{rule:[pins]}, ok}.
    errors: a regex that does not compile.  warnings: a rule that matches no row at all (renamed nets / a typo)."""
    errors, warnings, matches, sample = [], [], {}, {}
    texts = [(re.sub(r"\s+", " ", str(r.fields.get("ball_name") or r.fields.get("port0") or "?")), record_text(r, text_of)) for r in records]

    def probe(label, pat):
        rx, err = _compile(pat)
        if err:
            errors.append(f"{label}: invalid pattern {pat!r} ({err})")
            return
        hit = [p for p, t in texts if rx.search(t)]
        matches[label] = len(hit)
        sample[label] = hit[:5]
        if not hit:
            warnings.append(f"{label}: {pat!r} matches no row in this workbook")
    have = {}
    for r in records:
        for k, v in r.fields.items():
            if v not in (None, ""):
                have[str(k)] = have.get(str(k), 0) + 1
    cols = profile.get("columns") or {}
    for grp in ("primary", "secondary"):
        for k in cols.get(grp) or []:
            n = have.get(k, 0)
            matches[f"columns.{grp}.{k}"] = n
            if n == 0:
                warnings.append(f"columns.{grp}: this workbook has no filled column named {k!r}")
            elif n < max(3, len(records) // 100):
                warnings.append(f"columns.{grp}: column {k!r} is filled in only {n} row(s) - too sparse to decide membership")
    for x in cols.get("ignore") or []:
        _rx, err = _compile(x)
        if err:
            errors.append(f"columns.ignore: invalid pattern {x!r} ({err})")
    for kind, ks in (profile.get("keywords") or {}).items():
        for i, k in enumerate(ks):
            probe(f"keywords.{kind}[{i}]", k)
    d = profile.get("display") or {}
    for i, k in enumerate(d.get("scope") or []):
        probe(f"display.scope[{i}]", k)
    for i, k in enumerate(d.get("dedicated") or []):
        probe(f"display.dedicated[{i}]", k)
    for i, k in enumerate(d.get("ignore") or []):
        probe(f"display.ignore[{i}]", k)
    for r in d.get("roles") or []:
        if not isinstance(r, dict) or not r.get("role") or not r.get("pattern"):
            errors.append(f"display.roles: every entry needs 'role' and 'pattern' (got {r!r})")
            continue
        probe(f"display.roles[{r['role']}]", r["pattern"])
    return {"errors": errors, "warnings": warnings, "matches": matches, "sample": sample, "ok": not errors}


PROMPT = """You help adapt a PinMux-to-Linux-Device-Tree tool to a new hardware workbook.
You get sample rows (pin, signal name, net, remark, selected interface).  Answer ONLY with JSON of this shape:
{"columns": {"primary": [column names], "secondary": [column names]},
 "keywords": {"spi": [regex...], "uart": [...], "i2c": [...], "usb": [...], "eth": [...], "display": [...]},
 "display": {"scope": [regex...], "dedicated": [regex...], "roles": [{"role": "backlight|reset|interrupt|detect|enable|fault|standby|test|status|other", "pattern": regex}]}}
Columns: 'primary' = columns that say what the pin is CONFIGURED as (selected interface / function / pinmuxed name); 'secondary' = columns that say what it is USED for (signal or net names); never list a column that holds every possible function of the pad.  Use only column names from the COLUMNS list.
Rules: regexes are Python, case-insensitive, matched against the row text.  Use only words that actually appear in the rows given.  Add at most 8
patterns per list.  'dedicated' means pads that carry a differential/lane display signal and are not GPIO.  Never invent names.  No prose."""


def propose(records, project, soc=None, text_of=None, max_rows=120, hint="") -> dict:
    """AI suggests keyword/display patterns from the workbook's own words.  Python then compiles each pattern, keeps only the ones that match at least one row,
    and returns the profile as confirmed=false for a person to confirm.  -> {status, profile, validation, dropped, note, calls}"""
    from app import llm_client
    client = llm_client.get_client(FEATURE)
    if client is None:
        return {"status": "unavailable", "note": "AI is not configured or 'generic_draft' is not in LLM_FEATURES", "calls": 0}
    seen, rows = set(), []
    for r in records:
        t = re.sub(r"\s+", " ", record_text(r, text_of))[:200]
        sig = str(r.fields.get("gen5_signal_name") or "")
        if sig and sig not in seen:
            seen.add(sig)
            rows.append(f"{r.fields.get('ball_name') or r.fields.get('port0') or '?'} | {t}")
        if len(rows) >= max_rows:
            break
    try:
        resp = client.chat.completions.create(messages=[{"role": "system", "content": PROMPT},
                                                        {"role": "user", "content": (f"WHAT THE PERSON SAYS IS WRONG: {hint}\n" if hint else "") + f"PROJECT: {project}\nSOC: {soc or 'unknown'}\nCOLUMNS (name, rows filled, samples):\n" + json.dumps(column_report(records)) + "\nROWS:\n" + "\n".join(rows)}],
                                              temperature=0.0, max_tokens=1800)
    except llm_client.LLMError as e:
        return {"status": "error", "note": str(e), "calls": 1}
    raw = re.sub(r"^```[a-z]*\n|\n```$", "", (resp.choices[0].message.content or "").strip())
    try:
        data = json.loads(raw)
    except Exception:
        return {"status": "error", "note": "the AI did not return JSON", "calls": 1}
    prof = copy.deepcopy(DEFAULT)
    prof.update(name=slug(project) or "project", confirmed=False, soc=soc or "", source="AI proposal")
    prof["keywords"], dropped = {}, []
    known = {c["column"] for c in column_report(records, 400)}
    cd = data.get("columns") or {}
    for grp in ("primary", "secondary"):
        got = [c for c in (cd.get(grp) or []) if isinstance(c, str)]
        good = [c for c in got if c in known]
        dropped += [f"column {c!r}: not in this workbook" for c in got if c not in known]
        if good:
            prof["columns"][grp] = good
    texts = [record_text(r, text_of) for r in records]

    def keep(pat):
        rx, err = _compile(pat) if isinstance(pat, str) else (None, "not text")
        if err:
            dropped.append(f"{pat!r}: {err}")
            return False
        if not any(rx.search(t) for t in texts):
            dropped.append(f"{pat!r}: matches no workbook row")
            return False
        return True
    for kind, ks in (data.get("keywords") or {}).items():
        if kind in ("spi", "uart", "i2c", "usb", "eth", "display") and isinstance(ks, list):
            good = [k for k in ks[:8] if keep(k)]
            if good:
                prof["keywords"][kind] = good
    d = data.get("display") or {}
    for key in ("scope", "dedicated"):
        good = [k for k in (d.get(key) or [])[:8] if keep(k)]
        if good:
            prof["display"][key] = good + [x for x in DEFAULT["display"][key] if x not in good]
    roles = [r for r in (d.get("roles") or [])[:12] if isinstance(r, dict) and r.get("role") in ("backlight", "reset", "interrupt", "detect", "enable", "fault", "standby", "test", "status", "other")
             and keep(r.get("pattern"))]
    if roles:
        prof["display"]["roles"] = roles + [r for r in DEFAULT["display"]["roles"] if r["pattern"] not in {x["pattern"] for x in roles}]
    return {"status": "ok", "profile": prof, "validation": validate(prof, records, text_of), "dropped": dropped, "calls": 1,
            "note": f"AI proposed patterns from {len(rows)} sample row(s); {len(dropped)} dropped because they did not compile or matched no row. Not confirmed."}
