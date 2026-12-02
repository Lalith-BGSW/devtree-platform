"""Checks that look ACROSS device-tree files: which pin states are referenced, which are missing, which labels collide,
and which workbook pins no state claims.

Nothing here is specific to a SoC, board or project. It reads device-tree text (tolerating the small syntax slips real vendor
files have) and workbook rows, and reports what it measured. It never edits a file.

  analyze(own, reference)      pin states defined in your files vs. `pinctrl-N = <&label>` references (yours + the BSP's)
  unreferenced_new_states()    states a run just generated that nothing references
  coverage(records, pins)      workbook TLMM pins with / without a pin state
"""
import re

_PIN_RE = re.compile(r"(?i)^gpio_?(\d+)$")


# ------------------------------------------------------------------ parser
def _strip(text):
    """Comments and preprocessor lines out; strings kept intact."""
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            out.append(" ")
            i = n if j < 0 else j + 2
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        else:
            out.append(c)
            i += 1
    s = "".join(out)
    return re.sub(r"(?m)^[ \t]*#[^\n]*$", "", s)


class Node:
    __slots__ = ("name", "labels", "props", "children", "parent")

    def __init__(self, name, labels, parent=None):
        self.name, self.labels, self.props, self.children, self.parent = name, labels, {}, [], parent


def _header(hdr):
    m = re.match(r"^((?:[A-Za-z_]\w*\s*:\s*)*)(.*)$", hdr.strip(), re.S)
    labels = re.findall(r"([A-Za-z_]\w*)\s*:", m.group(1))
    return labels, " ".join(m.group(2).split())


def parse(text):
    """-> root Node. Unbalanced braces do not stop it: a stray '}' is ignored and an unclosed node ends at the end of the text."""
    s = _strip(text)
    root = Node("/", [])
    stack, buf, i, n = [root], [], 0, len(s)
    while i < n:
        c = s[i]
        if c == '"':
            j = i + 1
            while j < n and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            buf.append(s[i:j + 1])
            i = j + 1
            continue
        if c == "{":
            labels, name = _header("".join(buf))
            buf = []
            node = Node(name, labels, stack[-1])
            stack[-1].children.append(node)
            stack.append(node)
        elif c == "}":
            buf = []
            if len(stack) > 1:
                stack.pop()
        elif c == ";":
            st = "".join(buf).strip()
            buf = []
            if st and not st.startswith("/"):
                m = re.match(r"^([\w,.+*#?@-]+)\s*=\s*(.*)$", st, re.S)
                if m:
                    stack[-1].props[m.group(1)] = m.group(2)
                elif re.fullmatch(r"[\w,.+*#?@-]+", st):
                    stack[-1].props[st] = True
        else:
            buf.append(c)
        i += 1
    return root


def _walk(node):
    yield node
    for c in node.children:
        yield from _walk(c)


def _pins_of(node):
    pins = []
    for n in [node] + node.children:
        v = n.props.get("pins")
        if isinstance(v, str):
            pins += re.findall(r'"([^"]+)"', v)
    return list(dict.fromkeys(pins))


def _is_state(node):
    """A pin state has `pins` itself (flat style) or in a direct child (mux / config / clk ... style). A wrapper that only
    groups states has neither."""
    return "pins" in node.props or any("pins" in c.props for c in node.children)


def _controller(node):
    p = node.parent
    while p is not None and p.name != "/":
        if re.search(r"(?i)tlmm|pinctrl", p.name) or any(re.search(r"(?i)tlmm|pinctrl", l) for l in p.labels):
            return (p.labels[0] if p.labels else p.name).lstrip("&")
        p = p.parent
    return ""


def _consumer(node):
    return (node.labels[0] + ": " if node.labels else "") + (node.name or "/")


def _norm_pin(p):
    m = _PIN_RE.match(p.strip())
    return f"gpio{int(m.group(1))}" if m else p.strip().lower()


def read(text, source=""):
    """-> {"states": [{label, node, pins, controller, file}], "refs": [{label, consumer, file}]}"""
    root = parse(text)
    states, refs = [], []
    for n in _walk(root):
        if n is root:
            continue
        if _is_state(n):
            pins = [_norm_pin(p) for p in _pins_of(n)]
            for lab in n.labels:
                states.append({"label": lab, "node": n.name, "pins": pins, "controller": _controller(n), "file": source})
        for k, v in n.props.items():
            if re.fullmatch(r"pinctrl-\d+", k) and isinstance(v, str):
                for lab in re.findall(r"&([A-Za-z_]\w*)", v):
                    refs.append({"label": lab, "consumer": _consumer(n), "file": source})
    return {"states": states, "refs": refs}


# ------------------------------------------------------------------ cross-file analysis
def analyze(own, reference=None):
    """own / reference: {file name: text}. Reference files are the BSP / board files you do not own: they only supply references and
    label definitions, so a state of yours that the BSP uses is not called unreferenced.
    -> {defined, unreferenced, undefined, duplicates, reference_given}"""
    reference = reference or {}
    own_r = {k: read(v, k) for k, v in own.items()}
    ref_r = {k: read(v, k) for k, v in reference.items()}
    defs, refs = {}, {}
    for side, group in (("own", own_r), ("reference", ref_r)):
        for r in group.values():
            for s in r["states"]:
                defs.setdefault(s["label"], []).append(dict(s, side=side))
            for x in r["refs"]:
                refs.setdefault(x["label"], []).append(x)
    unref = [dict(d[0]) for lab, d in defs.items() if d[0]["side"] == "own" and lab not in refs]
    undefined = [{"label": lab, "consumers": sorted({x["consumer"] for x in xs}), "files": sorted({x["file"] for x in xs})}
                 for lab, xs in refs.items() if lab not in defs]
    dup = [{"label": lab, "where": [{"file": d["file"], "node": d["node"], "side": d["side"], "pins": d["pins"]} for d in ds]}
           for lab, ds in defs.items() if len(ds) > 1]
    return {"defined": len(defs), "unreferenced": sorted(unref, key=lambda d: d["label"]), "undefined": sorted(undefined, key=lambda d: d["label"]),
            "duplicates": sorted(dup, key=lambda d: d["label"]), "reference_given": bool(reference)}


def unreferenced_new_states(before, after):
    """States present in `after` but not in `before` that no `pinctrl-N` in `after` references (a run's own output)."""
    old = {s["label"] for s in read(before or "")["states"]}
    cur = read(after or "")
    used = {x["label"] for x in cur["refs"]}
    seen, out = set(), []
    for s in cur["states"]:
        if s["label"] not in old and s["label"] not in used and s["label"] not in seen:
            seen.add(s["label"])
            out.append(s)
    return out


def unreferenced_comment(states, signal_of=None):
    signal_of = signal_of or {}
    lines = ["/* NEEDS REVIEW: pin states generated above that no node references. Add each one to the pinctrl-0 of the node that owns the",
             " * pin (or delete it if the pin is handled elsewhere). Python cannot know the owner. */"]
    for s in states:
        sigs = ", ".join(f"{p} ({signal_of[p]})" if signal_of.get(p) else p for p in s["pins"])
        lines.append(f"/*   - {s['label']}: {sigs} */")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ workbook coverage
def coverage(records, pins_with_state, ball_of=None, signal_of=None):
    """Workbook rows whose ball is a TLMM GPIO, split by whether any pin state names the pin.
    ball_of(rec) / signal_of(rec) say where a record keeps its ball name and signal (the callers know their workbook's columns).
    -> {claimed, gap: [{pin, signal, interface}], unused: [...], other_controller}
    gap    = the workbook gives the pin a signal but no state exists
    unused = no signal in the workbook (usually parked / not connected)"""
    ball_of = ball_of or (lambda r: r.fields.get("ball_name"))
    signal_of = signal_of or (lambda r: r.fields.get("gen5_signal_name") or r.fields.get("pinmuxed_name"))
    have = {_norm_pin(p) for p in pins_with_state}
    claimed, gap, unused, other = 0, [], [], 0
    seen = set()
    for r in records:
        f = r.fields
        ball = str(ball_of(r) or "").strip()
        m = _PIN_RE.match(ball)
        sig = " ".join(str(signal_of(r) or "").split())
        iface = str(f.get("selected_interface") or "").strip()
        if not m:
            if re.fullmatch(r"[A-Za-z]+_\d+", ball) and sig not in ("", "-"):
                other += 1
            continue
        pin = f"gpio{int(m.group(1))}"
        if pin in seen:
            continue
        seen.add(pin)
        if pin in have:
            claimed += 1
        elif sig in ("", "-"):
            unused.append({"pin": pin, "signal": "", "interface": iface})
        else:
            gap.append({"pin": pin, "signal": sig, "interface": iface})
    key = lambda d: int(d["pin"][4:])
    return {"claimed": claimed, "gap": sorted(gap, key=key), "unused": sorted(unused, key=key), "other_controller": other}


def claimed_pins(own, reference=None):
    """Pins that a state claims: every pin in your own files, plus the pins of a BSP state that something references."""
    out, used = set(), set()
    for text in (reference or {}).values():
        used |= {x["label"] for x in read(text)["refs"]}
    for text in own.values():
        r = read(text)
        used |= {x["label"] for x in r["refs"]}
        for s in r["states"]:
            out.update(s["pins"])
    for text in (reference or {}).values():
        for s in read(text)["states"]:
            if s["label"] in used:
                out.update(s["pins"])
    return out


# ------------------------------------------------------------------ report
def markdown(res, cov=None):
    L = ["# Pin states and coverage", ""]
    L.append(f"Pin-state labels found: **{res['defined']}**. The checks only see the files you gave"
             + ("." if res["reference_given"] else " - no BSP / board files were added, so a state used only by a file you did not give is listed as unreferenced."))
    L.append("")

    def sect(title, rows, head, fmt):
        L.append(f"## {title} ({len(rows)})")
        if not rows:
            L.append("None.\n")
            return
        L.append(head)
        L.append("|" + "---|" * (head.count("|") - 1))
        L.extend(fmt(x) for x in rows)
        L.append("")

    sect("Defined but not referenced", res["unreferenced"], "| State | Pins | In |",
         lambda s: f"| `{s['label']}` | {', '.join(s['pins'])} | {s['file'] or '-'} |")
    sect("Referenced but not defined", res["undefined"], "| Label | Used by | In |",
         lambda s: f"| `{s['label']}` | {'; '.join(s['consumers'])} | {', '.join(s['files'])} |")
    sect("Label defined more than once (dtc stops on this)", res["duplicates"], "| Label | Defined in |",
         lambda s: f"| `{s['label']}` | {'; '.join(w['file'] + ' (' + w['side'] + ')' for w in s['where'])} |")
    if cov is not None:
        L.append(f"## Workbook pins ({cov['claimed']} have a pin state)")
        L.append("")
        sect("With a signal but no pin state", cov["gap"], "| Pin | Signal | Interface |",
             lambda g: f"| {g['pin']} | {g['signal']} | {g['interface'] or '-'} |")
        L.append(f"No signal in the workbook (usually unused): {len(cov['unused'])} pin(s). "
                 + (f"Pins on another pin controller are not checked: {cov['other_controller']}." if cov["other_controller"] else ""))
        L.append("")
    return "\n".join(L)
