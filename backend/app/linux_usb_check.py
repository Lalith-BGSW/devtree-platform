"""Check Linux USB DTS info across a base file and everything it includes.

Pick a base file (e.g. sa8195-vm-la.dts). Its #include chain is followed through the uploaded folder; an included file that is not in the folder is
reported as "file not found". In the reachable files the USB controllers (nodes whose reg-names include core_base), their PHY (hsusb_phy_base) and
their interrupts are compared with the user's values. Wrong values are fixed in place, missing interrupts are added to the controller, and nothing the
tool cannot build safely (a whole controller or PHY node) is invented: it is reported instead. The uploaded files are never edited; fixes are copies.
Nothing is specific to one SoC or project."""
import re
from . import qnx_check as qc
from . import qnx_pass as qp

_INC = re.compile(r'^[ \t]*(?:#include|/include/)[ \t]*(["<])([^">]+)[">]', re.M)


def _norm(p):
    out = []
    for part in p.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if out:
                out.pop()
            continue
        out.append(part)
    return "/".join(out)


def resolve(inc, from_file, files):
    """Quoted include -> path in the uploaded set, or None. Same folder first, then any file whose path ends with the include."""
    cand = _norm((from_file.rsplit("/", 1)[0] + "/" if "/" in from_file else "") + inc)
    if cand in files:
        return cand
    hits = sorted(f for f in files if f == _norm(inc) or f.endswith("/" + _norm(inc)))
    return hits[0] if hits else None


def graph(files, base):
    """-> {'order': [paths from base, include order], 'missing': [{file, include}], 'headers': [system headers, not checked], 'edges': [(from, to)]}"""
    order, post, missing, headers, edges, seen = [], [], [], [], [], set()

    def visit(f):
        if f in seen:
            return
        seen.add(f)
        order.append(f)
        txt = qc._blank_comments(files[f])
        for kind, inc in _INC.findall(txt):
            if kind == "<":
                if inc not in headers:
                    headers.append(inc)
                continue
            tgt = resolve(inc, f, files)
            if tgt is None:
                missing.append({"file": f, "include": inc})
            else:
                edges.append((f, tgt))
                visit(tgt)
        post.append(f)          # included files come before the file that includes them: later in `post` wins when two files set the same property
    if base in files:
        visit(base)
    return {"order": order, "post": post, "missing": missing, "headers": headers, "edges": edges}


def _clean(name):
    return re.split(r"[;}]", name)[-1].split()[-1] if name.strip() else name


def _label_of(text, nd):
    m = re.match(r"\s*(\w+)\s*:", text[nd.start:nd.start + 80]) or re.search(r"(\w+)\s*:\s*$", text[:nd.start])
    return m.group(1) if m else None


def _scan(files, order):
    """Controllers, PHYs (by label) and their value spans in the reachable files."""
    nodes_all, labels = [], {}
    for f in order:
        nodes, _ = qc.parse_file(files[f], f)
        for path, nd in qc._walk(nodes):
            nd.file, nd.label, nd.clean = f, _label_of(files[f], nd), _clean(nd.name)
            nodes_all.append(nd)
            if nd.label:
                labels[nd.label] = nd
    over = {}
    for nd in nodes_all:
        if nd.clean.startswith("&"):
            over.setdefault(nd.clean[1:], []).append(nd)
    ctrls = []
    for nd in nodes_all:
        rn = qp._names(" ".join(v[0] for k, v in nd.props.items() if k == "reg-names"), "reg-names") if False else re.findall(r'"([^"]*)"', nd.props.get("reg-names", ("",))[0])
        if "core_base" in rn:
            ctrls.append((nd, rn))
    return ctrls, labels, nodes_all, over


def _pairs(nd):
    v = nd.props.get("reg")
    if not v:
        return []
    nums = [qp._num(x) for c in qp._cells(v[0]) for x in c.split()]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def _eff(nd, over, prop):
    """the node that owns the final value of a property: a later &label block overrides the original"""
    owner = nd
    for o in over.get(nd.label or "", []):
        if prop in o.props:
            owner = o
    return owner


def _read(files, order, pdc_offset):
    """-> {NAME: {'node','file','items': {key: {'kind','value'(addr,size | n | pdc), 'node','prop','idx'}}}}"""
    ctrls, labels, _, over = _scan(files, order)
    out = {}
    for nd, rn in ctrls:
        name = (nd.label or nd.clean).upper()
        items = {}
        pr = _pairs(nd)
        i = rn.index("core_base")
        if i < len(pr):
            items["core_base"] = {"kind": "loc", "value": pr[i], "node": nd, "idx": i}
        child = next((c for c in nd.children if "dwc3" in c.name or c.props.get("usb-phy")), None)
        phys = []
        for c in nd.children:
            phys += re.findall(r"&(\w+)", c.props.get("usb-phy", ("",))[0])
        phy = next((labels[p] for p in phys if p in labels and "hsusb_phy_base" in re.findall(r'"([^"]*)"', labels[p].props.get("reg-names", ("",))[0])), None)
        if phy:
            prn = re.findall(r'"([^"]*)"', phy.props["reg-names"][0])
            ppr = _pairs(phy)
            j = prn.index("hsusb_phy_base")
            if j < len(ppr):
                items["hsusb_phy_base"] = {"kind": "loc", "value": ppr[j], "node": phy, "idx": j}
        own_ie, own_nm = _eff(nd, over, "interrupts-extended"), _eff(nd, over, "interrupt-names")
        ie = own_ie.props.get("interrupts-extended")
        names = re.findall(r'"([^"]*)"', own_nm.props.get("interrupt-names", ("",))[0])
        if ie:
            for k, cell in enumerate(qp._cells(ie[0])):
                tok = cell.split()
                nm = names[k] if k < len(names) else f"irq{k}"
                if len(tok) >= 3 and tok[1] == "GIC_SPI" and qp._num(tok[2]) is not None:
                    items[nm] = {"kind": "intr", "value": qp._num(tok[2]) + 32, "node": own_ie, "prop": "interrupts-extended", "idx": k, "via": "spi"}
                elif tok and tok[0] == "&pdc" and len(tok) > 1 and qp._num(tok[1]) is not None:
                    pin = qp._num(tok[1])
                    items[nm] = {"kind": "intr", "value": pin + pdc_offset if pdc_offset is not None else None, "pin": pin,
                                 "node": own_ie, "prop": "interrupts-extended", "idx": k, "via": "pdc"}
        for c in nd.children:
            im = c.props.get("interrupts")
            if im:
                for k, cell in enumerate(qp._cells(im[0])):
                    tok = cell.split()
                    if len(tok) >= 2 and tok[0] == "GIC_SPI" and qp._num(tok[1]) is not None:
                        items[c.clean.split("@")[0].split(",")[-1]] = {"kind": "intr", "value": qp._num(tok[1]) + 32, "node": c, "prop": "interrupts", "idx": k, "via": "spi"}
        out[name] = {"node": nd, "file": nd.file, "items": items, "phy": phy, "own_ie": own_ie, "own_nm": own_nm}
    return out


def inventory(files, order):
    """nodes in the reachable files that have both compatible and reg (what a peripheral looks like), for the gap hints"""
    ctrls, labels, nodes_all, over = _scan(files, order)
    out = []
    for nd in nodes_all:
        if nd.clean.startswith("&") or "compatible" not in nd.props or "reg" not in nd.props:
            continue
        comp = re.findall(r'"([^"]*)"', nd.props["compatible"][0])
        out.append({"label": nd.label or "", "name": nd.clean, "compatible": ", ".join(comp), "file": nd.file})
        if len(out) >= 400:
            break
    return out


def controllers(files, order):
    """[{label, addr, file}] for every USB-style controller (core_base) in the reachable files"""
    ctrls, labels, nodes_all, over = _scan(files, order)
    out = []
    for nd, rn in ctrls:
        pr = _pairs(nd)
        i = rn.index("core_base")
        out.append({"label": (nd.label or nd.clean).upper(), "addr": pr[i][0] if i < len(pr) else None, "file": nd.file})
    return out


def tree(files, base):
    """what the base file reaches, without any data: for the Base files step"""
    files = {k.replace("\\", "/"): v for k, v in files.items()}
    if base not in files:
        return {"ok": False, "message": f"Base file '{base}' is not among the uploaded files."}
    g = graph(files, base)
    return {"ok": True, "reached": g["order"], "edges": g["edges"], "headers": g["headers"],
            "missing_includes": g["missing"], "inventory": inventory(files, g["order"]), "controllers": controllers(files, g["order"])}


def _fmt(v):
    return f"0x{v:x}"


def run(files, base, spec, pdc_offset=None, placement=None, aliases=None):
    """placement None: a missing interrupt is added inside its controller (old behaviour). A dict {item id: file | "NEW:name"}: only items with an
    entry are added, where the user said; the rest stay missing and carry `place` options so the screen can ask.
    aliases {"USB1": "USB_1"}: your controller name -> the label the files use."""
    aliases = {k.upper(): v.upper() for k, v in (aliases or {}).items()}
    files = {k.replace("\\", "/"): v for k, v in files.items()}
    ctrls, problems = qp.parse(spec)
    if pdc_offset is not None:       # without an offset, "pdc N" values are compared with the file's PDC pins directly
        problems += qp.resolve_pdc(ctrls, pdc_offset)
    problems += qp.check(ctrls)
    if any(p[0] == "error" for p in problems):
        return {"ok": False, "data_problems": [{"level": a, "message": b} for a, b in problems], "items": [], "files": [], "report_text": ""}
    g = graph(files, base)
    if base not in files:
        return {"ok": False, "data_problems": [{"level": "error", "message": f"Base file '{base}' is not among the uploaded files."}], "items": [], "files": [], "report_text": ""}
    have = _read(files, g["order"], pdc_offset)
    items, edits, notes = [], [], []
    for c in ctrls:
        cname = c["name"].upper()
        got = have.get(aliases.get(cname, cname))
        wants = [("loc", r) for r in c["regions"]] + [("intr", q) for q in c["irqs"]]
        if got is None:
            if placement is not None:
                _missing_controller(files, g, cname, aliases.get(cname, cname), c, wants, placement, items, edits, notes, base)
                continue
            for kind, w in wants:
                items.append({"id": f"{cname}.{w['key']}", "controller": cname, "label": f"{cname} {w['key']}", "kind": kind, "status": "missing", "data": _want(kind, w), "base": "", "file": "", "detail": f"controller {cname} is not in any file reachable from {base}; it was not added (a whole controller needs its clocks, supplies and compatible from the platform)"})
            continue
        for kind, w in wants:
            k = w["key"]
            ent = got["items"].get(k)
            row = {"id": f"{cname}.{k}", "controller": cname, "label": f"{cname} {k}", "kind": kind, "data": _want(kind, w), "file": got["file"]}
            if ent is None:
                _add_missing(files, got, kind, w, row, edits, notes, placement, g)
                items.append(row)
                continue
            row["file"] = ent["node"].file
            if kind == "loc":
                cur = ent["value"]
                row["base"] = f"{_fmt(cur[0])}, {_fmt(cur[1])}"
                if _loc_same(cur, w):
                    row.update(status="ok", detail="")
                else:
                    row.update(status="wrong", detail=f"{row['base']} -> {row['data']}")
                    edits.append(("reg", ent, (w["addr"], cur[1] if w["size"] is None else w["size"])))
            else:
                cur = ent["value"]
                row["base"] = f"pdc {ent['pin']}" if ent["via"] == "pdc" and (cur is None or w["n"] is None) else str(cur)
                same = _same(ent, w)
                if same is None:
                    why = "base uses an SPI number but your value is a PDC pin" if w["n"] is None else f"base uses PDC pin {ent['pin']}; enter the PDC offset to compare it with {w['n']}"
                    row.update(status="decision", detail=why)
                elif same:
                    row.update(status="ok", detail="")
                else:
                    if w["n"] is None:
                        newcell = w["pdc"]
                    elif ent["via"] == "pdc" and pdc_offset is not None and w["n"] >= pdc_offset:
                        newcell = w["n"] - pdc_offset
                    elif ent["via"] == "spi" and w["n"] >= 32:
                        newcell = w["n"] - 32
                    else:
                        row.update(status="decision", detail=f"{row['base']} vs {w['n']}: cannot convert back to a cell value")
                        items.append(row)
                        continue
                    row.update(status="wrong", detail=f"{row['base']} -> {row['data']}")
                    edits.append(("irq", ent, newcell))
            items.append(row)
        known = {w["key"] for _, w in wants}
        for k, ent in got["items"].items():
            if k not in known:
                items.append({"id": f"{cname}.{k}.x", "controller": cname, "label": f"{cname} {k}", "kind": ent["kind"], "status": "extra", "data": "",
                              "base": ("" if ent["kind"] == "intr" and ent["value"] is None else (str(ent["value"]) if ent["kind"] == "intr" else f"{_fmt(ent['value'][0])}, {_fmt(ent['value'][1])}")),
                              "file": ent["node"].file, "detail": "in the base file, not in your data; left alone"})
    new_files, edit_notes = _apply(files, edits, base)
    notes += edit_notes
    # verify by reading the edited files again
    g2 = graph(new_files, base)
    have2 = _read(new_files, g2["order"], pdc_offset)
    pending = []
    for it in items:
        if it["status"] in ("wrong", "missing") and "was not added" not in it["detail"] and "not added" not in it["detail"]:
            cn, key = it["controller"], it["label"].split(" ", 1)[1]
            if it["kind"] == "node":
                if aliases.get(cn, cn) not in have2 and "waiting" not in it["detail"]:
                    pending.append(it["label"])
                continue
            ent = have2.get(aliases.get(cn, cn), {}).get("items", {}).get(key)
            w = next((w for c in ctrls if c["name"].upper() == cn for _, w in [("loc", r) for r in c["regions"]] + [("intr", q) for q in c["irqs"]] if w["key"] == key), None)
            okv = ent is not None and w is not None and ((ent["kind"] == "loc" and _loc_same(ent["value"], w)) or (ent["kind"] == "intr" and _same(ent, w) is True))
            if not okv:
                pending.append(it["label"])
    changed = [f for f in new_files if new_files[f] != files.get(f)]
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("ok", "wrong", "missing", "decision", "extra")}
    ver = {"ok": not pending, "pending": pending, "decisions": [i["label"] for i in items if i["status"] == "decision"], "parse_problems": [],
           "duplicates": [], "lines_changed": {f: qc._changed_lines(files.get(f, ""), new_files[f]) for f in changed}}
    not_found = [{"file": m["file"], "include": m["include"]} for m in g["missing"]]
    md = [f"# Linux base DTS check (base: {base})", "", f"Files reached from the base: {len(g['order'])}", "",
          "Include chain:"] + [f"- {a} -> {b}" for a, b in g["edges"]] + ["", "File not found:"] + ([f"- {m['file']} includes \"{m['include']}\"" for m in not_found] or ["- none"]) + \
         ["", "| Item | Your data | Base DTS | Result | File | Detail |", "|---|---|---|---|---|---|"] + \
         [f"| {r['label']} | {r['data']} | {r['base']} | {r['status']} | {r['file']} | {r['detail']} |" for r in items] + \
         ["", "Verification: " + ("passed" if ver["ok"] else "NOT passed: " + ", ".join(pending))] + [f"- {n}" for n in notes]
    import io, zipfile, base64
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        for f in changed:
            z.writestr(f, new_files[f])
        z.writestr("linux_dts_check_report.md", "\n".join(md) + "\n")
    for it in items:
        it.setdefault("component", "USB")      # next components (UART, SPI, I2C ...) set their own name here
    return {"ok": True, "mode": "linux", "summary": summary, "items": items, "verify": ver, "notes": notes,
            "reached": g2["order"], "edges": g2["edges"], "headers": g2["headers"],
            "missing_includes": not_found,
            "files": [{"path": f, "changed": f in changed, "text": new_files[f] if f in changed else ""} for f in g2["order"]],
            "report_text": "\n".join(md) + "\n", "zip_b64": base64.b64encode(zb.getvalue()).decode(),
            "diffs": {f: qc.unified(files.get(f, ""), new_files[f], f) for f in changed},
            "data_problems": [{"level": a, "message": b} for a, b in problems]}


def _spec_without(spec, hold):
    """the spec text with the held items taken out ('USB0.dp_hs_phy_irq' drops that line, 'USB0.controller' drops the whole [USB0] block)"""
    hold = {h.upper() for h in hold}
    out, cur, skip = [], "", False
    for raw in spec.splitlines():
        line = raw.split("#", 1)[0].strip()
        m = re.fullmatch(r"\[\s*([^\]]+?)\s*\]", line)
        if m:
            cur = m.group(1).upper()
            skip = f"{cur}.CONTROLLER" in hold
            if not skip:
                out.append(raw)
            continue
        if skip:
            continue
        if "=" in line and f"{cur}.{line.split('=', 1)[0].strip().upper()}" in hold:
            continue
        out.append(raw)
    return "\n".join(out) + "\n"


def run_reviewed(files, base, spec, pdc_offset=None, placement=None, aliases=None, hold=None):
    """like run(), but items in `hold` are only analysed: their fixes are not applied until the person ticks them.
    Rows come from the full analysis; files, diffs, report and verification come from the run without the held items."""
    full = run(files, base, spec, pdc_offset, placement, aliases)
    held = {h.upper() for h in (hold or [])}
    if not full.get("ok") or not held:
        return full
    live = {i["id"].upper() for i in full["items"] if i["status"] in ("wrong", "missing") and i["id"].upper() in held}
    # the controller question: holding it holds its rows too
    ctl = {i["id"].upper().split(".")[0] for i in full["items"] if i["id"].upper().endswith(".CONTROLLER") and i["id"].upper() in live}
    live |= {i["id"].upper() for i in full["items"] if i["id"].upper().split(".")[0] in ctl and i["status"] in ("wrong", "missing")}
    if not live:
        return full
    part = run(files, base, _spec_without(spec, live), pdc_offset, placement, aliases)
    if not part.get("ok"):
        return full
    mine = {i["id"]: i for i in part["items"]}
    items = []
    for i in full["items"]:
        if i["id"].upper() in live:
            j = dict(i)
            j["held"] = True
            j["detail"] = "waiting for your OK: " + (re.sub(r"^added", "would add", i["detail"]) or "differs from the document")
            items.append(j)
        else:
            items.append(mine.get(i["id"], i))
    out = dict(part)
    out["items"] = items
    out["summary"] = {k: sum(1 for i in items if i["status"] == k) for k in ("ok", "wrong", "missing", "decision", "extra")}
    out["notes"] = list(part.get("notes", [])) + [f"{len(live)} change(s) from your documents are waiting for your OK; nothing was changed for them."]
    return out


def _loc_same(cur, w):
    """a register block matches when the address (and, if the data gives one, the size) is the same"""
    return cur[0] == w["addr"] and (w["size"] is None or cur[1] == w["size"])


def _want(kind, w):
    if kind == "loc":
        return _fmt(w["addr"]) if w["size"] is None else f"{_fmt(w['addr'])}, {_fmt(w['size'])}"
    return f"pdc {w['pdc']}" if w["n"] is None else str(w["n"])


def _same(ent, w):
    """does the base entry already hold this wanted interrupt? returns True/False, or None when it cannot be told"""
    if w["n"] is None:                      # user gave "pdc N" and there is no offset
        return (ent["pin"] == w["pdc"]) if ent["via"] == "pdc" else None
    if ent["value"] is None:                # base uses a PDC pin, user gave a GIC number, no offset
        return None
    return ent["value"] == w["n"]


def _add_missing(files, got, kind, w, row, edits, notes, placement=None, g=None):
    nd = got["node"]
    oie, onm = got["own_ie"], got["own_nm"]
    if kind == "loc":
        row.update(status="missing", base="", detail="not in the base file; a register block is not added automatically (it needs its reg-names slot in the platform's node)")
        return
    if "interrupts-extended" not in oie.props or "interrupt-names" not in onm.props:
        row.update(status="missing", base="", detail="controller has no interrupts-extended / interrupt-names to extend; not added")
        return
    n = w["n"]
    pin = w.get("pdc")
    if pin is not None:
        cell = f"<&pdc {pin} IRQ_TYPE_EDGE_RISING>"
    elif n is not None and n >= 32:
        cell = f"<&intc GIC_SPI {n - 32} IRQ_TYPE_LEVEL_HIGH>"
    else:
        row.update(status="missing", base="", detail="not added: a number below 32 is not a shared interrupt (SPI)")
        return
    note = f"{cell}; trigger type assumed, check it against the datasheet"
    if placement is None:
        row.update(status="missing", base="", detail=f"added {note}")
        edits.append(("add", {"node": oie, "nm": onm}, (cell, w["key"])))
        return
    home = oie.file
    post = (g or {}).get("post", [])
    later = post[post.index(home) + 1:] if home in post else []
    row["place"] = {"suggested": home, "files": ([home] if oie.file == onm.file else []) + later, "can_new": bool(nd.label)}
    choice = (placement.get(row["id"]) or "").strip()
    if not choice:
        row.update(status="missing", base="", detail="not found in any linked file; choose where to add it")
        return
    if choice == home and oie.file == onm.file:
        row.update(status="missing", base="", detail=f"added to {home}: {note}")
        edits.append(("add", {"node": oie, "nm": onm}, (cell, w["key"])))
    elif not nd.label:
        row.update(status="missing", base="", detail="this controller has no label, so another file cannot override it; choose its own file")
    elif choice.startswith("NEW:") or choice in later:
        row.update(status="missing", base="", detail=f"added through an override block in {choice[4:] if choice.startswith('NEW:') else choice}: {note}")
        edits.append(("ov", {"node": oie, "nm": onm, "label": nd.label}, (choice, cell, w["key"])))
    else:
        row.update(status="missing", base="", detail=f"{choice} is not read after the controller's own file, so an override there could be ignored; choose a later file or a new file")


def _patches_for(text, lst):
    """(start, end, replacement) patches for the in-place edits of one file"""
    patches = []
    for kind, ent, val in lst:
        nd = ent["node"]
        if kind == "reg":
            v = nd.props["reg"]
            idx = ent["idx"] * 2
            tokens = list(re.finditer(r"<([^>]*)>", text[v[1]:v[2]]))
            pos = 0
            for c in tokens:
                for p in re.finditer(r"\S+", c.group(1)):
                    if pos in (idx, idx + 1):
                        old = p.group(0)
                        num = val[0] if pos == idx else val[1]
                        s = v[1] + c.start(1) + p.start()
                        width = len(old) - 2 if old.lower().startswith("0x") and pos == idx else 0
                        patches.append((s, s + len(old), f"0x{num:0{width}x}" if width and num < 16 ** width else f"0x{num:x}"))
                    pos += 1
        elif kind == "irq":
            v = nd.props[ent["prop"]]
            cell = list(re.finditer(r"<([^>]*)>", text[v[1]:v[2]]))[ent["idx"]]
            tok = list(re.finditer(r"\S+", cell.group(1)))
            t = tok[1] if (ent["prop"] == "interrupts" or ent["via"] == "pdc") else tok[2]
            s = v[1] + cell.start(1) + t.start()
            patches.append((s, s + len(t.group(0)), str(val)))
        elif kind == "add":
            cell, name = val
            v1, v2 = nd.props["interrupts-extended"], ent["nm"].props["interrupt-names"]

            def pad(v):
                seg = text[v[1]:v[2]]
                if "\n" in seg:
                    return "\n" + re.match(r"[ \t]*", seg.rsplit("\n", 1)[1]).group(0)
                ls = text.rfind("\n", 0, v[1]) + 1
                return "\n" + re.match(r"[ \t]*", text[ls:]).group(0) + "\t\t"
            patches.append((v1[2], v1[2], f",{pad(v1)}{cell}"))
            patches.append((v2[2], v2[2], f",{pad(v2)}\"{name}\""))
    return patches


def _value_after_patches(text, span, patches):
    """the text of a property value with this file's own in-place fixes already applied (an override block must carry them, or it would undo them)"""
    seg = text[span[1]:span[2]]
    for s, e, r in sorted((p for p in patches if span[1] <= p[0] and p[1] <= span[2]), key=lambda x: -x[0]):
        seg = seg[:s - span[1]] + r + seg[e - span[1]:]
    return seg.strip()


def _irq_cell(w):
    if w.get("pdc") is not None:
        return f"<&pdc {w['pdc']} IRQ_TYPE_EDGE_RISING>"
    if w["n"] is not None and w["n"] >= 32:
        return f"<&intc GIC_SPI {w['n'] - 32} IRQ_TYPE_LEVEL_HIGH>"
    return None


def _controller_block(label, parent, c):
    """DTS text for a whole controller (and its PHY) built only from the user's own values; platform items (compatible, clocks, supplies) are left for the vendor"""
    regs = {r["key"]: r for r in c["regions"]}
    core = regs.get("core_base")
    if core is None:
        return None, "needs a core_base value to create the controller"
    if any(r["size"] is None for r in regs.values()):
        return None, "the data gives an address without a size, and a controller cannot be created without sizes: type them"
    extra = [r for k, r in regs.items() if k not in ("core_base", "hsusb_phy_base")]
    ctl = [core] + extra
    cells, names, dw = [], [], None
    for q in c["irqs"]:
        cell = _irq_cell(q)
        if cell is None:
            continue
        if q["key"] == "dwc3":
            dw = cell.replace("<&intc ", "<") if q.get("pdc") is None else None
        else:
            cells.append(cell); names.append(q["key"])
    phy = regs.get("hsusb_phy_base")
    pl = f"{label}_hsphy"
    out = [f"&{parent} {{" if parent else "/ {"]
    if phy:
        out += [f"\t{pl}: hsphy@{phy['addr']:x} {{", f"\t\treg = <{_fmt(phy['addr'])} {_fmt(phy['size'])}>;", '\t\treg-names = "hsusb_phy_base";', "\t};", ""]
    out.append(f"\t{label}: usb@{core['addr']:x} {{")
    out.append("\t\treg = " + ", ".join(f"<{_fmt(r['addr'])} {_fmt(r['size'])}>" for r in ctl) + ";")
    out.append("\t\treg-names = " + ", ".join(f'"{r["key"]}"' for r in ctl) + ";")
    if cells:
        out.append("\t\tinterrupts-extended = " + ",\n\t\t\t\t".join(cells) + ";")
        out.append("\t\tinterrupt-names = " + ", ".join(f'"{n}"' for n in names) + ";")
    out.append("\t\t/* compatible, clocks, resets and supplies come from the platform: add them here */")
    if dw or phy:
        out.append(f"\t\tdwc3@{core['addr']:x} {{")
        if dw:
            out.append(f"\t\t\tinterrupts = {dw};")
        if phy:
            out.append(f"\t\t\tusb-phy = <&{pl}>;")
        out.append("\t\t};")
    out += ["\t};", "};", ""]
    return "\n".join(out), ""


def _missing_controller(files, g, cname, fname, c, wants, placement, items, edits, notes, base):
    """the whole controller is in no reachable file: one question (which file), then it is built from the user's values"""
    ctrls_, labels, nodes_all, over = _scan(files, g["order"])
    soc = labels.get("soc")
    parent, pfile = ("soc", soc.file) if soc else (None, None)
    post = g["post"]
    ok_files = [f for f in post if pfile is None or f not in post or post.index(f) >= post.index(pfile)]
    usbish = next((f for f in ok_files if "usb" in f.lower()), "")
    suggested = usbish or (pfile if pfile in ok_files else "") or (base if base in ok_files else "")
    rid = f"{cname}.controller"
    row = {"id": rid, "controller": cname, "label": f"{cname} controller", "kind": "node", "status": "missing", "data": "whole controller", "base": "", "file": ""}
    rows = [{"id": f"{cname}.{w['key']}", "controller": cname, "label": f"{cname} {w['key']}", "kind": kind, "status": "missing", "data": _want(kind, w), "base": "", "file": ""} for kind, w in wants]
    items.append(row)
    items.extend(rows)
    row["place"] = {"suggested": suggested, "files": ok_files, "can_new": True}
    choice = (placement.get(rid) or "").strip()
    wait = "waiting for the place of the controller"
    if not choice:
        row["detail"] = "not found in any linked file; choose where to add it"
        for r in rows:
            r["detail"] = wait
        return
    label = fname.lower()
    block, why = _controller_block(label, parent, c)
    if block is None:
        row["detail"] = "not added: " + why
        for r in rows:
            r["detail"] = "not added: " + why
        return
    if not (choice.startswith("NEW:") or choice in ok_files):
        row["detail"] = f"{choice} is read before {pfile}, where the parent node is defined; choose a later file or a new file"
        for r in rows:
            r["detail"] = wait
        return
    where = qc.new_file_path(choice[4:], base) if choice.startswith("NEW:") else choice
    edits.append(("ctrl", {"node": None}, (choice, block)))
    row["file"] = where
    row["detail"] = ("added to new file " if choice.startswith("NEW:") else "added to ") + where
    for r in rows:
        r["file"] = where
        r["detail"] = "added with the controller"
    notes.append(f"{cname}: built from your values only; trigger types are assumed, and compatible, clocks, resets and supplies must come from the platform")


def _put_block(new, pm, files, target, block, base, notes, banner, included, named_paths=None):
    if target.startswith("NEW:"):
        if named_paths is not None:
            if target not in named_paths:
                named_paths[target] = qc.unique_new_file_path(target[4:], base, set(new) | set(named_paths.values()))
            path = named_paths[target]
        else:
            path = qc.new_file_path(target[4:], base)
        new[path] = new.get(path, banner) + "\n" + block
        if base in files and path not in included:
            included.add(path)
            rel = path[len(base.rsplit("/", 1)[0]) + 1:] if "/" in base and path.startswith(base.rsplit("/", 1)[0] + "/") else path
            pm.setdefault(base, []).append(qc.add_include_edit(files[base], rel))
            notes.append(f"new file {path} created and included from {base}")
    else:
        end = len(files[target])
        pm.setdefault(target, []).append((end, end, ("" if files[target].endswith("\n") else "\n") + "\n" + block))


def _apply(files, edits, base=""):
    new, notes = dict(files), []
    work, ov, ctrl, included = {}, {}, [], set()
    named_paths = {}
    for kind, ent, val in edits:
        if kind == "ctrl":
            ctrl.append(val)
        elif kind == "ov":
            ov.setdefault((val[0], ent["label"], id(ent["node"])), (ent, []))[1].append(val[1:])
        else:
            work.setdefault(ent["node"].file, []).append((kind, ent, val))
    pm = {f: _patches_for(files[f], lst) for f, lst in work.items()}
    # override blocks: one per target file and controller, holding the full merged lists (including this run's in-place fixes)
    for (target, label, _i), (ent, adds) in ov.items():
        oie, onm = ent["node"], ent["nm"]
        v1, v2 = oie.props["interrupts-extended"], onm.props["interrupt-names"]
        cur1 = _value_after_patches(files[oie.file], v1, pm.get(oie.file, []))
        cur2 = _value_after_patches(files[onm.file], v2, pm.get(onm.file, []))
        cells = ",\n\t\t\t".join(c for c, _n in adds)
        names = ", ".join(f'"{n}"' for _c, n in adds)
        block = f"&{label} {{\n\tinterrupts-extended = {cur1},\n\t\t\t{cells};\n\tinterrupt-names = {cur2}, {names};\n}};\n"
        _put_block(new, pm, files, target, block, base, notes, "// added by the base DTS check: overrides to include after the platform files\n", included, named_paths)
    for target, block in ctrl:
        _put_block(new, pm, files, target, block, base, notes, "// added by the base DTS check: USB content missing from the platform files\n", included, named_paths)
    for f, patches in pm.items():
        text = files[f]
        for s, e, r in sorted(patches, key=lambda x: -x[0]):
            text = text[:s] + r + text[e:]
        new[f] = text
    return new, notes
