"""Check QNX base DTS files (a whole folder, files linked by shared node paths and #include) against the user's data.

Merges every file by node path (the build merges them the same way), finds the pass-through entries under guest-passthroughs/type-loc and
type-intr, and compares them with the values the user supplies (same value list as qnx_pass). Per item: ok / wrong / missing / decision.
Edits go to COPIES only; the result is re-read and re-checked before it is reported. Knows no SoC, project or OS name.
"""
from __future__ import annotations
import io, re, zipfile, base64, difflib
from app import qnx_pass as qp

_SECTION = ("guest-passthroughs",)


# ---------------------------------------------------------------- parsing (keeps offsets so edits are exact)
def _blank_comments(t: str) -> str:
    out, i, n, in_s = [], 0, len(t), False
    while i < n:
        c = t[i]
        if in_s:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(t[i + 1]); i += 2; continue
            if c == '"':
                in_s = False
            i += 1; continue
        if c == '"':
            in_s = True; out.append(c); i += 1; continue
        if t.startswith("/*", i):
            j = t.find("*/", i + 2); j = n if j < 0 else j + 2
            out.append("".join("\n" if x == "\n" else " " for x in t[i:j])); i = j; continue
        if t.startswith("//", i):
            j = t.find("\n", i); j = n if j < 0 else j
            out.append(" " * (j - i)); i = j; continue
        out.append(c); i += 1
    return "".join(out)


class Node:
    def __init__(self, name, start, file):
        self.name, self.start, self.file = name, start, file
        self.end = start; self.body_start = start; self.body_end = start
        self.props = {}      # name -> (value_text, val_start, val_end)
        self.children = []
        self.parent = None

    def path(self):
        return (self.parent.path() if self.parent else "") + "/" + self.name if self.parent else self.name

    def prop_str(self, k):
        v = self.props.get(k)
        m = re.search(r'"((?:[^"\\]|\\.)*)"', v[0]) if v else None
        return m.group(1) if m else None

    def prop_nums(self, k):
        v = self.props.get(k)
        if not v:
            return None
        m = re.search(r"<([^>]*)>", v[0])
        if not m:
            return None
        out = [qp._num(x) for x in m.group(1).split()]
        return None if any(x is None for x in out) else out


def parse_file(text: str, file: str):
    """-> (root nodes, problems). Tolerant: an unbalanced file still yields what was read, with a problem listed."""
    t = _blank_comments(text)
    n, problems = len(t), []

    def skip_ws(i):
        while i < n and t[i].isspace():
            i += 1
        return i

    def scan_to(i, stops):
        """index of the first char in stops outside strings and <...>; -1 if none"""
        in_s = False; ang = 0
        while i < n:
            c = t[i]
            if in_s:
                if c == "\\": i += 2; continue
                if c == '"': in_s = False
            elif c == '"': in_s = True
            elif c == "<": ang += 1
            elif c == ">": ang = max(0, ang - 1)
            elif c in stops and ang == 0:
                return i
            i += 1
        return -1

    def block(i, parent):
        nodes = []
        while True:
            i = skip_ws(i)
            if i >= n:
                return nodes, i, False
            if t[i] == "}":
                return nodes, i, True
            j = scan_to(i, ";{}")
            if j < 0:
                return nodes, n, False
            if t[j] == "}":            # statement without ';' before the closing brace
                i = j; continue
            head = t[i:j].strip()
            if t[j] == ";":
                if t.startswith("#", i) or not head:
                    i = j + 1; continue
                if "=" in head:
                    k, v = head.split("=", 1)
                    vs = t.index("=", i) + 1
                    while vs < n and t[vs].isspace(): vs += 1
                    parent.props[k.strip()] = (v.strip(), vs, vs + len(v.strip()))
                i = j + 1; continue
            # node
            name = re.sub(r"^[\w\-]+:\s*", "", head)
            name = re.sub(r"^(?:[\w\-]+:\s*)+", "", head).strip()
            nd = Node(name, i, file); nd.parent = parent if parent.name != "<file>" else None
            nd.body_start = j + 1
            kids, k, closed = block(j + 1, nd)
            nd.children = kids
            nd.body_end = k
            end = k + 1
            while end < n and t[end].isspace() and t[end] != "\n": end += 1
            if end < n and t[end] == ";": end += 1
            nd.end = end
            if not closed:
                problems.append(f"{file}: node '{name}' is never closed")
            nodes.append(nd)
            i = k + 1 if closed else n
        return nodes, i, True

    holder = Node("<file>", 0, file)
    nodes, i, closed = block(0, holder)
    stray = 0
    while i < n:                      # a stray '}' at top level: keep reading after it
        stray += 1
        more, i, closed = block(i + 1, holder)
        nodes += more
    if stray:
        problems.append(f"{file}: {stray} unmatched '}}'")
    return nodes, problems


def _walk(nodes, prefix=""):
    for nd in nodes:
        p = prefix + "/" + nd.name
        yield p, nd
        yield from _walk(nd.children, p)


def includes(text: str):
    return re.findall(r'^\s*(?:#include|/include/)\s*["<]([^">]+)[">]', text, re.M)


# ---------------------------------------------------------------- merged view of all files
def collect(files: dict):
    """files: {relative path: text} -> {'loc': [entry], 'intr': [entry], 'problems': [...], 'missing_includes': [...]}
    entry = {file, node, kind, addr/size/host/perms or n, comment, section (the block_comment just above)}"""
    loc, intr, problems, sections = [], [], [], []
    miss = []
    names = {f.replace("\\", "/") for f in files}
    for f, text in files.items():
        nodes, pr = parse_file(text, f)
        problems += pr
        for inc in includes(text):
            base = inc.replace("\\", "/")
            if not any(x == base or x.endswith("/" + base) for x in names):
                miss.append((f, inc))
        for path, nd in _walk(nodes):
            parts = path.strip("/").split("/")
            if len(parts) < 2:
                continue
            parent = parts[-2]
            if parent not in ("type-loc", "type-intr"):
                continue
            if "guest-passthroughs" not in parts:
                continue
            cmd = nd.prop_str("cmd")
            if cmd == "comment":
                sections.append((parent, nd.prop_str("block_comment") or "", nd.start, f))
                continue
            if cmd != "pass":
                continue
            ent = {"file": f, "node": nd, "comment": nd.prop_str("inline_comment") or "", "path": path}
            ent["section"] = next((c for (k, c, s, ff) in reversed(sections) if k == parent and ff == f and s < nd.start), "")
            if parent == "type-loc" and nd.prop_str("type") == "loc":
                a, s_, h = nd.prop_nums("guest_addr"), nd.prop_nums("size"), nd.prop_nums("host_addr")
                if a and s_:
                    ent.update(kind="loc", addr=a[0], size=s_[0], host=h[0] if h else None, perms=nd.prop_str("perms"))
                    loc.append(ent)
            elif parent == "type-intr" and nd.prop_str("type") == "intr":
                v = nd.prop_nums("intr")
                if v:
                    ent.update(kind="intr", n=v[0], n_end=v[1] if len(v) > 1 else v[0])
                    intr.append(ent)
    return {"loc": loc, "intr": intr, "problems": problems, "missing_includes": miss}


# ---------------------------------------------------------------- compare
def _hint(ent, *words):
    hay = (ent["comment"] + " " + ent["section"]).lower()
    return any(w and w.lower() in hay for w in words)


def _fmt(v):
    return f"0x{v:x}"


def compare(ctrls, view):
    """-> items. status: ok | wrong | missing | decision | extra"""
    items, used = [], set()
    n = 0
    for c in ctrls:
        for r in c["regions"]:
            n += 1
            iid = f"loc{n}"
            hits = [e for e in view["loc"] if e["addr"] == r["addr"]]
            label = f"{c['name']} {r['key']}"
            if hits:
                e = hits[0]; used.add(id(e)); diffs = []
                if e["size"] != r["size"]:
                    diffs.append(("size", _fmt(e["size"]), _fmt(r["size"])))
                if r.get("host_given") and e["host"] != r["host"]:
                    diffs.append(("host_addr", _fmt(e["host"]) if e["host"] is not None else "none", _fmt(r["host"])))
                if r.get("perms_given") and e["perms"] != r["perms"]:
                    diffs.append(("perms", e["perms"], r["perms"]))
                items.append({"id": iid, "kind": "loc", "label": label, "status": "wrong" if diffs else "ok", "diffs": diffs,
                              "where": f"{e['file']}", "entry": e, "want": r})
                continue
            near = [e for e in view["loc"] if id(e) not in used and _hint(e, c["name"] + " " + r["key"], r["key"], c["name"])]
            items.append({"id": iid, "kind": "loc", "label": label, "status": "decision" if near else "missing", "want": r,
                          "candidates": near[:3], "where": near[0]["file"] if near else ""})
        for q in c["irqs"]:
            n += 1
            iid = f"intr{n}"
            label = f"{c['name']} {q['key']}"
            if q["n"] is None:
                continue
            hits = [e for e in view["intr"] if e["n"] == q["n"]]
            if hits:
                used.add(id(hits[0]))
                items.append({"id": iid, "kind": "intr", "label": label, "status": "ok", "where": hits[0]["file"], "entry": hits[0], "want": q})
                continue
            near = [e for e in view["intr"] if id(e) not in used and _hint(e, c["name"] + " " + q["key"], q["key"])]
            items.append({"id": iid, "kind": "intr", "label": label, "status": "decision" if near else "missing", "want": q,
                          "candidates": near[:3], "where": near[0]["file"] if near else ""})
    for kind in ("loc", "intr"):
        for e in view[kind]:
            if id(e) in used:
                continue
            if any(_hint(e, c["name"]) for c in ctrls):
                items.append({"id": f"x{len(items)}", "kind": kind, "label": e["comment"] or e["section"] or e["path"], "status": "extra",
                              "where": e["file"], "entry": e})
    return items


# ---------------------------------------------------------------- edits on copies
def _indent_of(text, nd):
    ls = text.rfind("\n", 0, nd.start) + 1
    return text[ls:nd.start] if text[ls:nd.start].strip() == "" else "\t" * 7


def _new_node(kind, want, ctrl_name, ind):
    key = want["key"]
    if kind == "loc":
        lines = [f"passthrough@0x{want['addr']:x}{{", '\tcmd = "pass";', '\ttype = "loc";', f"\tguest_addr = <0x{want['addr']:x}>;",
                 f"\tsize = <0x{want['size']:x}>;", f'\tperms = "{want["perms"]}";', f"\thost_addr = <0x{want['host']:x}>;",
                 f'\tinline_comment = "{ctrl_name} {key}";', "};"]
    else:
        lines = [f"passthrough-intr@{want['n']}{{", '\tcmd = "pass";', '\ttype = "intr";', f"\tintr = <{want['n']} {want['n']} >;",
                 f'\tinline_comment = "{ctrl_name} {key}";', "};"]
    return "".join(f"{ind}{l}\n" for l in lines)


_INC_LINE = re.compile(r'^[ \t]*(?:#include|/include/)[ \t]*["<][^">]+[">][^\n]*$', re.M)


def add_include_edit(text, rel_name):
    """(pos, pos, text) that adds an #include for rel_name after the last include line of this file (or at its top)"""
    last = None
    for m in _INC_LINE.finditer(text):
        last = m
    line = f'#include "{rel_name}"'
    return (last.end(), last.end(), "\n" + line) if last else (0, 0, line + "\n")


def new_file_path(name, base):
    """where a file the user asked for is created: beside the base file, always a safe relative path ending in .dtsi/.dts"""
    n = safe_path(name.rsplit("/", 1)[-1] or "added.dtsi")
    if not re.search(r"\.(dtsi|dts|dtso)$", n, re.I):
        n += ".dtsi"
    d = base.rsplit("/", 1)[0] + "/" if base and "/" in base else ""
    return d + n


def unique_new_file_path(name, base, occupied):
    path = new_file_path(name, base)
    if path not in occupied:
        return path
    folder, _, leaf = path.rpartition("/")
    stem, dot, ext = leaf.rpartition(".")
    suffix = f".{ext}" if dot else ""
    index = 2
    while True:
        candidate = f"{folder + '/' if folder else ''}{stem}_{index}{suffix}"
        if candidate not in occupied:
            return candidate
        index += 1


def place_options(files, kind):
    """files that already hold a section of this kind (most entries first) -> {'suggested': file or '', 'files': [...]}"""
    want = "type-loc" if kind == "loc" else "type-intr"
    found = []
    for f, t in files.items():
        nodes = parse_file(t, f)[0]
        for path, nd in _walk(nodes):
            parts = path.strip("/").split("/")
            if parts[-1] == want and "guest-passthroughs" in parts:
                found.append((sum(1 for c in nd.children if c.prop_str("cmd") == "pass"), f))
    found.sort(key=lambda x: (-x[0], x[1]))
    fl = [f for _, f in found]
    return {"suggested": fl[0] if fl else "", "files": fl}


def plan_edits(files, items, ctrls, accept, placement=None, base=""):
    """-> (edits {file: [(start, end, text)]}, extra_files {path: text}, notes)
    placement None: missing items go to the file that holds the most entries (old behaviour). A dict {item id: file | "NEW:name"}: only items
    with an entry are added, where the user said; the others stay missing until they choose."""
    edits, extra, notes = {}, {}, []
    new_named = {}          # path -> {"loc": text, "intr": text}
    named_paths = {}

    def reserve_new_path(name):
        if name not in named_paths:
            named_paths[name] = unique_new_file_path(name, base, set(files) | set(new_named))
        return named_paths[name]

    ctrl_of = {}
    for c in ctrls:
        for r in c["regions"]: ctrl_of[id(r)] = c["name"]
        for q in c["irqs"]: ctrl_of[id(q)] = c["name"]
    parsed = {f: parse_file(t, f)[0] for f, t in files.items()}
    holders = {"type-loc": None, "type-intr": None}
    by_file = {"type-loc": {}, "type-intr": {}}
    guest = None
    for f, nodes in parsed.items():
        for path, nd in _walk(nodes):
            parts = path.strip("/").split("/")
            if parts[-1] in holders and "guest-passthroughs" in parts:
                # the file that already holds the most entries of this kind gets the new ones
                have = sum(1 for c in nd.children if c.prop_str("cmd") == "pass")
                by_file[parts[-1]][f] = (f, nd, have)
                cur = holders[parts[-1]]
                if cur is None or have > cur[2]:
                    holders[parts[-1]] = (f, nd, have)
            if parts[-1].startswith("gvm-") and guest is None:
                guest = parts[-1][4:-3] if parts[-1].endswith("_dt") else parts[-1][4:]
    add_by_kind = {"loc": "", "intr": ""}
    for it in items:
        want = it.get("want")
        if it["status"] == "wrong":
            e = it["entry"]; nd = e["node"]
            for field, _have, new in it["diffs"]:
                if field == "perms":
                    v = nd.props["perms"]; edits.setdefault(e["file"], []).append((v[1], v[2], f'"{want["perms"]}"'))
                else:
                    v = nd.props[field]; edits.setdefault(e["file"], []).append((v[1], v[2], f"<{new}>"))
        elif it["status"] == "missing" or (it["status"] == "decision" and it["id"] in accept):
            kind = it["kind"]
            cname = ctrl_of.get(id(want), "")
            h = holders["type-loc" if kind == "loc" else "type-intr"]
            if placement is not None:
                pl = (placement.get(it["id"]) or "").strip()
                if not pl:
                    continue                                   # waiting for the user's choice
                if pl.startswith("NEW:"):
                    path = reserve_new_path(pl[4:])
                    new_named.setdefault(path, {"loc": "", "intr": ""})[kind] += _new_node(kind, want, cname, "\t" * 7)
                    continue
                h = by_file["type-loc" if kind == "loc" else "type-intr"].get(pl)
                if h is None:
                    path = reserve_new_path(pl) if pl not in files else None
                    if path is None:
                        notes.append(f"{it['label']}: {pl} has no type-{kind} section, so it was not added there")
                        continue
                    new_named.setdefault(path, {"loc": "", "intr": ""})[kind] += _new_node(kind, want, cname, "\t" * 7)
                    continue
            if h is None:
                add_by_kind[kind] += _new_node(kind, want, cname, "\t" * 7)
            else:
                f, nd, _n = h
                ind = _indent_of(files[f], nd.children[0]) if nd.children else "\t" * 7
                txt = files[f]
                ls = txt.rfind("\n", 0, nd.body_end) + 1
                if txt[ls:nd.body_end].strip() == "":
                    edits.setdefault(f, []).append((ls, ls, _new_node(kind, want, cname, ind)))     # own line: insert above the closing brace
                else:
                    edits.setdefault(f, []).append((nd.body_end, nd.body_end, "\n" + _new_node(kind, want, cname, ind)))
            if it["status"] == "decision":
                # the base entry at the other address / number is replaced, not duplicated
                for c in it.get("candidates", [])[:1]:
                    nd = c["node"]
                    edits.setdefault(c["file"], []).append((nd.start, nd.end, ""))
                    notes.append(f"{it['label']}: removed the old entry at {c.get('addr') and _fmt(c['addr']) or c.get('n')} ({c['file']}) and added the new one")
    g0 = guest or "guest"
    for path, parts_ in new_named.items():
        body = qp.GVM_HEADER + "/ {\n    qcom_gvms {\n" + "\t\t\tqcom_gvm1 {\n" + f"\t\t\t\tgvm-{g0}_dt {{\n\t\t\t\t\tguest-passthroughs{{\n"
        for name, k in (("type-loc", "loc"), ("type-intr", "intr")):
            body += f"\t\t\t\t\t\t{name}{{\n{parts_[k]}\t\t\t\t\t\t}};\n"
        body += "\t\t\t\t\t};\n\t\t\t\t};\n\t\t\t};\n    };\n};\n"
        extra[path] = body
        if base in files:
            rel = path[len(base.rsplit("/", 1)[0]) + 1:] if "/" in base and path.startswith(base.rsplit("/", 1)[0] + "/") else path
            edits.setdefault(base, []).append(add_include_edit(files[base], rel))
            notes.append(f"new file {path} created and included from {base}")
        else:
            notes.append(f"new file {path} created (no base file given, so nothing includes it yet)")
    if add_by_kind["loc"] or add_by_kind["intr"]:
        g = guest or "guest"
        body = qp.GVM_HEADER + "/ {\n    qcom_gvms {\n" + "\t\t\tqcom_gvm1 {\n" + f"\t\t\t\tgvm-{g}_dt {{\n\t\t\t\t\tguest-passthroughs{{\n"
        for name, k in (("type-loc", "loc"), ("type-intr", "intr")):
            body += f"\t\t\t\t\t\t{name}{{\n{add_by_kind[k]}\t\t\t\t\t\t}};\n"
        body += "\t\t\t\t\t};\n\t\t\t\t};\n\t\t\t};\n    };\n};\n"
        extra["qnx_usb_passthrough_added.dtsi"] = body
        notes.append("No type-loc / type-intr section was found in any file for some missing items: they are in the new file qnx_usb_passthrough_added.dtsi")
    return edits, extra, notes


def apply_edits(files, edits):
    out = {}
    for f, text in files.items():
        es = sorted(edits.get(f, []), key=lambda e: e[0], reverse=True)
        for s, e, new in es:
            text = text[:s] + new + text[e:]
        out[f] = text
    return out


def unified(a: str, b: str, path: str, cap=400) -> str:
    lines = list(difflib.unified_diff(a.splitlines(), b.splitlines(), f"a/{path}", f"b/{path}", lineterm="", n=2))
    return "\n".join(lines[:cap]) + (f"\n... ({len(lines) - cap} more lines)" if len(lines) > cap else "")


def _changed_lines(a: str, b: str) -> int:
    n = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a.splitlines(), b.splitlines(), autojunk=False).get_opcodes():
        if tag != "equal":
            n += max(i2 - i1, j2 - j1)
    return n


# ---------------------------------------------------------------- run
def safe_path(name: str, i: int = 0) -> str:
    """relative path with no drive, leading slash or '..' (the names go into a zip and into the report)"""
    parts = [x for x in re.split(r"[\\/]+", name or "") if x not in ("", ".", "..") and not re.match(r"^[A-Za-z]:$", x)]
    return "/".join(parts) or f"file{i}.dtsi"


def run(files: dict, spec: str, pdc_offset=None, accept=None, guest="guest", placement=None, base="") -> dict:
    accept = set(accept or [])
    ctrls, problems = qp.parse(spec)
    problems += qp.resolve_pdc(ctrls, pdc_offset)
    problems += qp.check(ctrls)
    if any(r["size"] is None for c in ctrls for r in c["regions"]):
        problems.append(("error", "an address without a size (size=any) is only supported for Linux checks; give 'address, size' for the guest"))
    errs = [p for p in problems if p[0] == "error"]
    if errs:
        return {"ok": False, "data_problems": [{"level": a, "message": b} for a, b in problems], "items": [], "files": [], "report_text": ""}
    view = collect(files)
    items = compare(ctrls, view)
    edits, extra, notes = plan_edits(files, items, ctrls, accept, placement, base)
    new_files = apply_edits(files, edits)
    new_files.update(extra)
    # verify: read the result again and compare again
    view2 = collect(new_files)
    items2 = compare(ctrls, view2)
    pending = [i for i in items2 if i["status"] in ("wrong", "missing")]
    decisions = [i for i in items2 if i["status"] == "decision"]
    dup = []
    seen = {}
    for e in view2["loc"]:
        seen.setdefault(e["addr"], []).append(e["file"])
    dup += [f"memory region 0x{a:x} appears {len(fs)} times ({', '.join(sorted(set(fs)))})" for a, fs in seen.items() if len(fs) > 1]
    seen = {}
    for e in view2["intr"]:
        seen.setdefault(e["n"], []).append(e["file"])
    dup += [f"interrupt {a} appears {len(fs)} times ({', '.join(sorted(set(fs)))})" for a, fs in seen.items() if len(fs) > 1]
    changed = [f for f in new_files if new_files[f] != files.get(f)]
    ver = {"ok": not pending and not view2["problems"], "pending": [i["label"] for i in pending], "decisions": [i["label"] for i in decisions],
           "parse_problems": view2["problems"], "duplicates": dup,
           "lines_changed": {f: _changed_lines(files.get(f, ""), new_files[f]) for f in changed}}
    summary = {s: sum(1 for i in items if i["status"] == s) for s in ("ok", "wrong", "missing", "decision", "extra")}

    def row(i):
        e = i.get("entry"); w = i.get("want")
        base = ""
        if e:
            base = (f"{_fmt(e['addr'])}, {_fmt(e['size'])}" if e["kind"] == "loc" else str(e["n"]))
        data = ""
        if w:
            data = (f"{_fmt(w['addr'])}, {_fmt(w['size'])}" if i["kind"] == "loc" else str(w["n"]))
        extra_t = ""
        if i["status"] == "wrong":
            extra_t = "; ".join(f"{f}: {a} -> {b}" for f, a, b in i["diffs"])
        if i["status"] == "decision":
            c = i["candidates"][0]
            extra_t = f"base has {(_fmt(c['addr']) if c['kind'] == 'loc' else c['n'])} at {c['file']} ('{c['comment'] or c['section']}')"
        out = {"id": i["id"], "kind": i["kind"], "label": i["label"], "status": i["status"], "data": data, "base": base,
               "file": i.get("where", ""), "detail": extra_t}
        if i["status"] == "missing" and placement is not None:
            out["place"] = _cp(files, i["kind"])
            pl = (placement.get(i["id"]) or "").strip()
            out["detail"] = ("not found in any linked file; choose where to add it" if not pl else
                             f"added to new file {new_file_path(pl[4:], base)}" if pl.startswith("NEW:") else f"added to {pl}")
        return out
    _po = {}

    def _cp(fs, kind):                              # computed once per kind, not once per item
        if kind not in _po:
            _po[kind] = place_options(fs, kind)
        return _po[kind]
    rows = [row(i) for i in items]
    md = ["# QNX base DTS check", "", f"Files read: {len(files)}", "",
          "| Item | Your data | Base DTS | Result | File | Detail |", "|---|---|---|---|---|---|"]
    md += [f"| {r['label']} | {r['data']} | {r['base']} | {r['status']} | {r['file']} | {r['detail']} |" for r in rows]
    md += ["", "Verification: " + ("passed, no item left wrong or missing" if ver["ok"] else "NOT passed: " + ", ".join(ver["pending"] + ver["parse_problems"]))]
    if decisions:
        md += ["", "Needs your decision (address or number differs from the base): " + ", ".join(ver["decisions"])]
    if dup:
        md += ["", "Repeated in the merged files: " + "; ".join(dup)]
    for f, c in view["missing_includes"]:
        md.append(f"- {f}: include '{c}' not found among the uploaded files")
    md += [f"- {n}" for n in notes]
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in changed:
            z.writestr(f, new_files[f])
        z.writestr("qnx_check_report.md", "\n".join(md) + "\n")
    for r_ in rows:
        r_.setdefault("component", "USB")
    return {"ok": True, "summary": summary, "items": rows, "verify": ver, "notes": notes,
            "missing_includes": [{"file": a, "include": b} for a, b in view["missing_includes"]],
            "diffs": {f: unified(files.get(f, ""), new_files[f], f) for f in changed},
            "files": [{"path": f, "changed": f in changed, "text": new_files[f] if f in changed else ""} for f in sorted(new_files)],
            "report_text": "\n".join(md) + "\n", "zip_b64": base64.b64encode(zbuf.getvalue()).decode(),
            "data_problems": [{"level": a, "message": b} for a, b in problems]}
