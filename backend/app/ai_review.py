"""AI review: the AI works on a COPY of a Python-generated file and proposes line edits; Python decides which edits stay.

The Python-generated file is never touched.  The result is a second file, clearly labelled "AI-corrected copy", with every change listed with its reason.
Edits are small and exact (replace / insert_after / delete a line that occurs exactly once), so nothing can be silently rewritten, and each edit is accepted only if:
  - its anchor line exists exactly once in the Python file,
  - the copy still has balanced braces,
  - every pin it introduces is a pin the original file already uses or one the workbook rows name (the AI cannot invent a pin),
  - it does not mention the project/SoC name (nothing project-specific).
Nothing in here knows any project, SoC or board name.
"""
import difflib, json, os, re

HEADER = ("/* AI-CORRECTED COPY of {name}. The Python-generated file is unchanged and is the reference.\n"
          " * {n} edit(s) proposed by the AI and accepted by Python's checks; review every line before use. */\n")

PROMPT = """You review a device-tree file that a Python generator produced from a pin-mux workbook, and you propose CORRECTIONS to a COPY of it.
You get a review guide, the generated file, the workbook rows behind the file's pins (markdown table), related rows NOT in the file (markdown table), and optionally a note from the person.
Return ONLY JSON: {"checklist":[{"check":"<short name>","result":"ok|problem|unclear","detail":"<what you compared>"}],
"edits":[{"op":"replace","old":"<one exact line of the file>","new":"<replacement, may be several lines>","reason":"<why, citing the row>"},
{"op":"insert_after","anchor":"<one exact line of the file>","new":"<lines to add>","reason":""},{"op":"delete","old":"<one exact line>","reason":""}],"notes":"<anything you could not fix>"}
The checklist must follow the guide's list, one entry per check, with what you actually compared. Only say "ok" for something you compared.
If the line you want to change appears more than once in the file, add "pin":"<a pin of the node it belongs to>" to the edit so Python can find the right one.
If the file looks right, return an empty edits list. Do not report a problem unless a row in the table contradicts the file; quote the row value you compared. No prose outside the JSON.

REVIEW GUIDE:
"""

GUIDE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review_guides")


def load_guide(kind=""):
    """-> (guide_markdown, spec). A guide named after the kind wins, else default.md. The ```json block holds the format checks Python runs."""
    text = ""
    for n in (kind, "default"):
        f = os.path.join(GUIDE_DIR, f"{n}.md")
        if n and os.path.exists(f):
            text = open(f, encoding="utf-8").read()
            break
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    try:
        spec = json.loads(m.group(1)) if m else {}
    except ValueError:
        spec = {}
    return text, spec if isinstance(spec, dict) else {}


def rows_markdown(rows, title):
    """workbook rows as a markdown table: the workbook's own column names, the cell text."""
    if not rows:
        return f"### {title}\n(none)\n"
    cols = []
    for r in rows:
        for k in r:
            if k not in cols and k != "python_reason":
                cols.append(k)
    if len(cols) > 14:  # wide workbooks: keep the columns that say what the pin does, drop ids / register bit-fields / duplicates of the same data
        good = re.compile(r"ball_name|selected|pinmux_setting|signal|port\d|direction|drv|drive|pull|func|resetvalue|remark|comment|interface", re.I)
        bad = re.compile(r"^reg|shdw|schematic_block|_ball_id|regsetting|netlist_review|^id$", re.I)
        pri, seen = [], set()
        for c in cols:  # a column whose values repeat an earlier column's (the same ball name under four SoC variants) adds nothing
            sig = tuple(str(r.get(c, "")) for r in rows)
            if "ball_name" in c.lower() and any("ball_name" in x.lower() for x in pri):
                continue  # one ball-name column is enough
            if good.search(c) and not bad.search(c) and sig not in seen:
                seen.add(sig); pri.append(c)
        cols = [c for c in cols if c in pri[:20]] or cols[:14]
    if any("python_reason" in r for r in rows):
        cols.append("python_reason")
    cell = lambda v: str(v).replace("|", "/").replace("\n", " ")[:70]
    out = [f"### {title}", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(cell(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out) + "\n"


def _blocks(text):
    """[(name, depth, body_text)] for every `name { ... }` block, found by brace matching (strings/comments ignored)."""
    clean = re.sub(r'"[^"\n]*"', lambda m: '"' + "x" * (len(m.group(0)) - 2) + '"', text)
    clean = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: " " * len(m.group(0)), clean, flags=re.S)
    out, stack = [], []
    for i, ch in enumerate(clean):
        if ch == "{":
            head = clean[max(0, clean.rfind(";", 0, i) , clean.rfind("}", 0, i), clean.rfind("{", 0, i)) + 1:i].strip() if i else ""
            name = re.split(r"[\s:]+", head.split(":")[-1].strip() or head)[-1] if head else ""
            stack.append((name, i))
        elif ch == "}" and stack:
            name, st = stack.pop()
            out.append((name, len(stack), text[st + 1:i]))
    return out


def facts_and_checks(text, spec, known_text, rows_sent, rows_left, sibling_text=""):
    """what Python itself can state about the file: counts, the guide's format checks, pins vs workbook. No AI involved."""
    blocks = _blocks(text)
    pins = _pins_in(text)
    nodes = [b for b in blocks if b[0] not in ("mux", "config") and any(c[0] in ("mux", "config") and c[1] == b[1] + 1 and c[2] in b[2] for c in blocks)]
    if not nodes:  # a layout without mux/config sub-blocks: the innermost blocks that hold a pins line
        pb = [b for b in blocks if re.search(r"\bpins\s*=", b[2])]
        nodes = [b for b in pb if not any(o is not b and o[1] > b[1] and o[2] in b[2] and re.search(r"\bpins\s*=", o[2]) for o in pb)]
    if not nodes and not pins:  # a consumer / overlay file: its nodes are the top-level &label { } blocks
        nodes = [b for b in blocks if b[1] == 0 and b[0]]
    checks = []
    refs = sorted({n for g in re.findall(r"pinctrl-\d+\s*=\s*<([^>]*)>", text) for n in re.findall(r"&([A-Za-z0-9_]+)", g)})
    if refs:
        defined = set(re.findall(r"\b([A-Za-z0-9_]+)\s*:", sibling_text + "\n" + text))
        miss = [r for r in refs if r not in defined]
        checks.append({"ok": not miss, "label": "Every pinctrl reference is a pin state defined in the generated pin-state file",
                       "detail": f"{len(refs) - len(miss)} of {len(refs)} references" + (f"; not defined: {', '.join(miss[:4])}" if miss else "")})
    for c in spec.get("blocks") or []:
        if not isinstance(c, dict) or not c.get("block"):
            continue
        sel = [b for b in blocks if b[0] == c["block"]]
        need = [n for n in c.get("needs") or []]
        bad = [b for b in sel if any(not re.search(rf"\b{re.escape(n)}\b", b[2]) for n in need)]
        checks.append({"ok": None if not sel else not bad, "label": c.get("label") or c["block"],
                       "detail": "no such block in this file" if not sel else (f"{len(sel) - len(bad)} of {len(sel)} blocks" )})
    kt = known_text.lower()
    unknown = sorted(p for p in pins if p.lower() not in kt and not _gpio_num_ok(p, known_text))
    checks.append({"ok": not unknown if pins else None, "label": "Every pin in the file is a pin of the workbook",
                   "detail": (f"{len(pins) - len(unknown)} of {len(pins)} pins" if pins else "no pins lines") + (f"; not found: {', '.join(unknown[:4])}" if unknown else "")})
    return {"facts": {"rows": rows_sent, "nodes": len(nodes), "pins": len(pins), "left": rows_left}, "checks": checks}


def _drive_num(cell):
    """the drive strength a workbook cell states: 'x4', '1: x4' (index then value), '4mA' -> '4'. Anything else -> None (not checked, never guessed)."""
    t = str(cell or "")
    m = re.search(r"(?<![a-z0-9])x\s*(\d+)\b", t, re.I) or re.search(r"(?<!\d)(\d+)\s*_?\s*mA\b", t, re.I)
    return m.group(1) if m else None


def pin_checks(text, rows):
    """Python's own comparison of what the file says per pin with the workbook row: drive-strength number vs the row's drive text, function name vs the row's text.
    -> {"drive": {"checked": n, "bad": [..]}, "function": {...}}; the workbook's own column names decide which column is the drive column (any key containing 'drive')."""
    res = {"drive": {"checked": 0, "bad": []}, "function": {"checked": 0, "bad": []}, "bias": {"checked": 0, "bad": []}}
    rowfor = {}
    for r in rows:
        txt = " | ".join(str(v) for v in r.values()).lower()
        for tok in re.findall(r"[a-z][a-z0-9_]{1,40}", txt):
            rowfor.setdefault(tok.replace("_", ""), r)
    for name, depth, body in _blocks(text):
        if name in ("mux", "config"):
            continue
        kids = [b for b in _blocks(body) if b[0] in ("mux", "config") and b[1] == 0]
        if not kids:
            continue
        for kname, _d, kbody in kids:
            pins = _pins_in(kbody)
            for pin in pins:
                r = rowfor.get(pin.lower().replace("_", ""))
                if not r:
                    continue
                if kname == "config":
                    m = re.search(r"drive-strength\s*=\s*<\s*(\d+)\s*>", kbody)
                    dcol = next((v for k, v in r.items() if re.search(r"drive|drv", str(k), re.I) and _drive_num(v)), None)
                    dn = _drive_num(dcol)
                    bm = re.search(r"\bbias-(pull-up|pull-down|disable|bus-hold)\b", kbody)
                    pull = next((str(v) for v in r.values() if re.search(r"(pull[_ -]?up|pull[_ -]?down|no[_ -]?pull|keeper|bus[_ -]?hold)", str(v), re.I)), None)
                    off = next((str(v) for k, v in r.items() if re.search(r"pull.*(enable|_en\b)|(enable|_en)\b.*pull", str(k), re.I)
                                and re.match(r"\s*(0\b|disable|off|no\b)", str(v), re.I)), None)
                    if off:  # a separate "pull enable = 0 / disable" column: the pull direction column is then irrelevant
                        pull = off
                    if pull:
                        want = ("pull-up" if re.search(r"pull[_ -]?up", pull, re.I) else "pull-down" if re.search(r"pull[_ -]?down", pull, re.I)
                                else "bus-hold" if re.search(r"keeper|bus[_ -]?hold", pull, re.I) else "disable")
                        if off:
                            want = "disable"
                        got = bm.group(1) if bm else "disable"
                        res["bias"]["checked"] += 1
                        if got != want:
                            res["bias"]["bad"].append(f"{pin}: file bias-{got}, row {pull}")
                    if m and dn:
                        res["drive"]["checked"] += 1
                        if m.group(1) != dn:
                            res["drive"]["bad"].append(f"{pin}: file {m.group(1)}, row {dcol}")
                if kname == "mux":
                    fm = re.search(r'function\s*=\s*"([^"]+)"', kbody)
                    if fm:
                        res["function"]["checked"] += 1
                        if fm.group(1).lower() not in " | ".join(str(v) for v in r.values()).lower():
                            res["function"]["bad"].append(f"{pin}: file {fm.group(1)}, not in the row")
    return res


def dispute(item, pc):
    """Python's verdict on one AI checklist entry that says 'problem'. -> text or ''. Only drive-strength and function are cross-checked."""
    t = (item.get("check", "") + " " + item.get("detail", "")).lower()
    for key in ("drive", "function", "bias"):
        if key in t.replace("drive-strength", "drive") and pc[key]["checked"]:
            if not pc[key]["bad"]:
                return f"Python compared all {pc[key]['checked']} {key} value(s) in the file with the rows and found no difference, so this claim looks wrong."
            return f"Python also finds {len(pc[key]['bad'])} difference(s): " + "; ".join(pc[key]["bad"][:3])
    return ""


def chunks(text, limit=9000):
    """split a long file at top-level boundaries so each AI call sees a piece it can read in full (edits are still applied to the whole file)."""
    if len(text) <= limit:
        return [text]
    out, cur, depth = [], [], 0
    for line in text.split("\n"):
        cur.append(line)
        depth += line.count("{") - line.count("}")
        if depth <= 1 and line.strip() in ("};", "}") or (depth == 0 and line.strip() == ""):
            if sum(len(x) + 1 for x in cur) >= limit * 0.6:
                out.append("\n".join(cur)); cur = []
        elif sum(len(x) + 1 for x in cur) >= limit * 1.4 and depth <= 2:
            out.append("\n".join(cur)); cur = []
    if cur:
        out.append("\n".join(cur))
    return out


PIN_RX = re.compile(r'"([A-Za-z][A-Za-z0-9_]{1,40})"')


def _pins_in(text):
    """tokens inside `pins = "a", "b";` lines (works for any pinctrl style)."""
    out = set()
    for line in text.splitlines():
        if re.search(r"\bpins\s*=", line):
            out |= set(PIN_RX.findall(line))
    return out


def _balanced(text):
    depth = 0
    for ch in re.sub(r'"[^"\n]*"|/\*.*?\*/|//[^\n]*', "", text, flags=re.S):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _gpio_num_ok(tok, blob):
    m = re.fullmatch(r"(?i)gpio_?(\d+)", tok)
    return bool(m) and re.search(rf"(?i)(gpio|tlmm)[_ ]?{m.group(1)}(?!\d)", blob) is not None


def _scoped_hits(lines, hits, pin):
    """the line repeats: pick the occurrence inside the smallest block that has a `pins` line naming `pin`. -> [i] or None."""
    stack, spans = [], []
    for i, l in enumerate(lines):
        clean = re.sub(r'"[^"]*"', '""', re.sub(r"//.*$", "", l))
        for ch in clean:
            if ch == "{":
                stack.append(i)
            elif ch == "}" and stack:
                spans.append((stack.pop(), i))
    pinlines = [i for i, l in enumerate(lines) if re.search(r"\bpins\s*=", l) and f'"{pin}"' in l]
    for a, b in sorted(spans, key=lambda x: x[1] - x[0]):
        if any(a <= i <= b for i in pinlines):
            inside = [h for h in hits if a <= h <= b]
            if len(inside) == 1:
                return inside
                def apply_edits(text, edits, allowed_pins, blob, forbidden=(), rows=None):
                    """-> (new_text, results).  Each result: {op, old, new, reason, accepted, why}.  Edits apply in order; a refused edit changes nothing."""
    return None

def apply_edits(text, edits, allowed_pins, blob, forbidden=(), rows=None):
    """-> (new_text, results).  Each result: {op, old, new, reason, accepted, why}.  Edits apply in order; a refused edit changes nothing."""
    results, cur = [], text
    for e in edits[:40]:
        if not isinstance(e, dict) or e.get("op") not in ("replace", "insert_after", "delete"):
            results.append({"op": str(e.get("op")) if isinstance(e, dict) else "?", "accepted": False, "why": "not an edit Python understands", "reason": "", "old": "", "new": ""})
            continue
        op = e["op"]
        key = e.get("anchor") if op == "insert_after" else e.get("old")
        new = e.get("new") or ""
        r = {"op": op, "old": key or "", "new": new, "reason": str(e.get("reason") or "")[:300], "accepted": False, "why": ""}
        results.append(r)
        if not isinstance(key, str) or not key.strip() or "\n" in key.strip("\n"):
            r["why"] = "the anchor must be one exact line of the file"
            continue
        lines = cur.split("\n")
        hits = [i for i, l in enumerate(lines) if l.strip() == key.strip()]
        sp = e.get("pin")
        if len(hits) > 1 and isinstance(sp, str) and sp.strip():
            scoped = _scoped_hits(lines, hits, sp.strip())
            if scoped is not None:
                hits = scoped
        if len(hits) != 1:
            r["why"] = "the line was not found exactly once in the Python file" if not hits else f"the line occurs {len(hits)} times, so the edit is ambiguous"
            continue
        if not isinstance(new, str) or (op != "delete" and not new.strip()):
            r["why"] = "no replacement text"
            continue
        low = new.lower()
        if any(w and len(w) >= 3 and w.lower() in low for w in forbidden):
            r["why"] = "mentions the project/SoC name; edits must not be project-specific"
            continue
        newpins = _pins_in(new) - allowed_pins
        newpins = {p for p in newpins if not _gpio_num_ok(p, blob)}
        if newpins:
            r["why"] = "introduces pin(s) the workbook rows do not name: " + ", ".join(sorted(newpins)[:4])
            continue
        i = hits[0]
        dm = re.search(r"drive-strength\s*=\s*<\s*(\d+)\s*>", new) if rows else None
        if dm:
            near = next((lines[j] for j in range(i, max(-1, i - 9), -1) if re.search(r"\bpins\s*=", lines[j])), "")
            for pin in ([sp.strip()] if isinstance(sp, str) and sp.strip() else []) + list(_pins_in(near)):
                row = next((rw for rw in rows if pin.lower() in " | ".join(str(v) for v in rw.values()).lower().replace('"', "").split(" | ") or pin.lower() in str(rw.get("ball_name", "")).lower()), None)
                dcol = next((v for k, v in (row or {}).items() if re.search(r"drive|drv", str(k), re.I) and _drive_num(v)), None)
                dn = _drive_num(dcol)
                if dn and dn != dm.group(1):
                    r["why"] = f"the workbook row for {pin} says drive {dcol}, not {dm.group(1)}; Python does not accept a value the workbook contradicts"
                    break
            if r["why"]:
                continue
        indent = re.match(r"\s*", lines[i]).group(0)
        body = [(indent + l.strip()) if l.strip() and not l.startswith((" ", "\t")) else l for l in new.split("\n")]
        trial = lines[:i] + body + lines[i + 1:] if op == "replace" else lines[: i + 1] + body + lines[i + 1:] if op == "insert_after" else lines[:i] + lines[i + 1:]
        t = "\n".join(trial)
        if not _balanced(t):
            r["why"] = "would leave unbalanced braces"
            continue
        cur = t
        r["accepted"], r["why"] = True, "applied"
    return cur, results


def diff(a, b, limit=200):
    out = list(difflib.unified_diff(a.splitlines(), b.splitlines(), "python", "ai_corrected", lineterm="", n=2))
    return "\n".join(out[:limit]) + (f"\n... ({len(out) - limit} more lines)" if len(out) > limit else "")


def marked(a, b):
    """the whole AI copy as [mark, line] pairs: ' ' unchanged, '-' Python's line the AI replaced/removed, '+' the AI's line."""
    A, B, out = a.split("\n"), b.split("\n"), []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if op == "equal":
            out += [[" ", l] for l in A[i1:i2]]
        else:
            out += [["-", l] for l in A[i1:i2]] + [["+", l] for l in B[j1:j2]]
    return out


def _json_of(content):
    """the JSON object in an AI reply, even when it is wrapped in a code fence or a sentence. -> dict or None."""
    raw = (content or "").strip()
    raw = re.sub(r"^```[a-z]*\s*|\s*```\s*$", "", raw)
    for cand in (raw, raw[raw.find("{"): raw.rfind("}") + 1] if "{" in raw and "}" in raw else ""):
        try:
            d = json.loads(cand)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return None


def ask(client, llm_error, name, text, data_md, guide_md, note, reference=""):
    ref = f"REFERENCE FILE (generated by the same run, NOT under review; for checking names the file refers to):\n{reference[:9000]}\n\n" if reference else ""
    user = f"{ref}FILE {name}:\n{text[:14000]}\n\nWORKBOOK DATA (markdown):\n{data_md[:16000]}\n\nNOTE FROM THE PERSON: {note or '(none)'}"
    msgs = [{"role": "system", "content": PROMPT + (guide_md or "")[:6000]}, {"role": "user", "content": user}]
    for attempt in (0, 1):
        try:
            resp = client.chat.completions.create(messages=msgs, temperature=0.0, max_tokens=4000)
        except llm_error as e:
            return None, str(e)
        d = _json_of(resp.choices[0].message.content)
        if d is not None:
            return d, ""
        msgs = msgs + [{"role": "user", "content": "Reply again with ONLY the JSON object described, nothing else."}]
    return None, "the AI did not return JSON (asked twice)"


def break_line(text):
    """self-test helper: -> (broken_text, original_line, broken_line) with one property made wrong AND unique in the file, or None."""
    lines = text.split("\n")
    for rx, mk in ((r"(drive-strength\s*=\s*<)(\d+)(>;)", lambda m, used: m.group(1) + next(str(n) for n in (14, 16, 18, 20) if str(n) not in used) + m.group(3)),
                   (r'(function\s*=\s*")([^"]*)(";)', lambda m, used: m.group(1) + "zz_test" + m.group(3))):
        for i, l in enumerate(lines):
            m = re.search(rx, l)
            if m:
                bl = l[:m.start()] + mk(m, text) + l[m.end():]
                if bl.strip() in {x.strip() for x in lines}:
                    continue
                return "\n".join(lines[:i] + [bl] + lines[i + 1:]), l, bl
    return None
