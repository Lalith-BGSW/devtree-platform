"""Reference documents for a component: keep them in memory, read what Python can read from their tables, and for the rest search them
(and, when AI is on, rewrite the question and read the best passages). Every value carries its document, page and the exact line.
Documents are kept in memory only, never written to disk, and forgotten when the server restarts or when asked."""
import hashlib, os, re, tempfile, threading, time

from app import components as comp
from app import dts_ai
from app import ref_docs as R
from app import ref_index as X

STORE = {}                      # session id -> {"seen": time, "docs": {doc id -> {name, component, pages, chunks}}}
MAX_BYTES = 40 * 1024 * 1024
MAX_DOCS = 12                   # per component, per session
SESSION_TTL = 4 * 3600          # a session's documents are dropped after this many idle seconds
MAX_SESSIONS = 40
DEFAULT_SID = "_"               # callers that pass no session (tests) share this one
_LOCK = threading.RLock()
_AI = threading.BoundedSemaphore(3)     # AI runs at the same time, all users together
AI_WAIT = 60


class Busy(Exception):
    pass


def _clean_sid(sid):
    sid = (sid or "").strip()
    return sid[:64] if re.fullmatch(r"[A-Za-z0-9_\-]{8,64}", sid) else DEFAULT_SID


def _space(sid, create=False):
    """one session's private documents; idle sessions are dropped here, so nothing needs a background job"""
    now = time.time()
    with _LOCK:
        for k in [k for k, v in STORE.items() if now - v["seen"] > SESSION_TTL]:
            del STORE[k]
        sp = STORE.get(sid)
        if sp is None and create:
            if len(STORE) >= MAX_SESSIONS:
                del STORE[min(STORE, key=lambda k: STORE[k]["seen"])]
            sp = STORE[sid] = {"seen": now, "docs": {}}
        if sp is not None:
            sp["seen"] = now
        return sp["docs"] if sp is not None else {}


class _ai_slot:
    """at most a few AI runs at once; others wait a little, then are told to try again"""
    def __enter__(self):
        if not _AI.acquire(timeout=AI_WAIT):
            raise Busy("Several AI runs are going on at the moment. Try again in a minute.")

    def __exit__(self, *a):
        _AI.release()


def ingest(name, data, component, sid=DEFAULT_SID):
    if component not in comp.COMPONENTS:
        raise ValueError(f"Unknown component '{component}'.")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{name} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    sid = _clean_sid(sid)
    docs = _space(sid, create=True)
    if sum(1 for d in docs.values() if d["component"] == component) >= MAX_DOCS:
        raise ValueError(f"A component takes at most {MAX_DOCS} documents; remove one first.")
    did = hashlib.sha1(name.encode() + data).hexdigest()[:12]
    if did not in docs or docs[did]["component"] != component:
        if name.lower().endswith(".pdf"):
            fd, path = tempfile.mkstemp(suffix=".pdf")
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                pgs = R.pages(path)
            finally:
                os.unlink(path)
        else:
            pgs = R.pages(data.decode("utf-8", errors="replace"))
        if not "".join(pgs).strip():
            raise ValueError(f"{name} has no text to read (a scanned or image-only file).")
        docs[did] = {"name": name, "component": component, "pages": pgs, "chunks": X.chunk_pages(pgs, name)}
    d = docs[did]
    return {"doc_id": did, "name": name, "component": component, "pages": len(d["pages"]), "chunks": len(d["chunks"]),
            "set": guess_set(name, d["pages"]), "tables": len(R.interrupt_tables(d["pages"])), "map_lines": len([e for e in R.memory_map(d["pages"])])}


_PART = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,4}\d{4,5}[A-Za-z]{0,2})(?![A-Za-z0-9])")


def guess_set(name, pgs):
    """the chip a document is about: the most frequent part-number-like word (letters + 4-5 digits) in its file name and first pages. A guess; the person can edit it."""
    seen = {}
    for w in _PART.findall(name):
        seen[w.upper()] = seen.get(w.upper(), 0) + 3
    for t in pgs[:6]:
        for w in _PART.findall(t):
            seen[w.upper()] = seen.get(w.upper(), 0) + 1
    return max(seen, key=lambda k: (seen[k], len(k))) if seen else ""


def forget(ids, sid=DEFAULT_SID):
    docs = _space(_clean_sid(sid))
    for i in ids:
        docs.pop(i, None)


def _docs(ids, sid=DEFAULT_SID):
    docs = _space(_clean_sid(sid))
    miss = [i for i in ids if i not in docs]
    if miss:
        raise KeyError("Some documents are no longer on the server (it was restarted, or they were idle for hours). Add them again.")
    return [(i, docs[i]) for i in ids]


def search(doc_ids, query, k=5, sid=DEFAULT_SID):
    ds = _docs(doc_ids, sid)
    idx = X.Index([c for _i, d in ds for c in d["chunks"]])
    return [{"doc": c["doc"], "page": c["page"], "score": c["score"], "text": c["text"]} for c in idx.search(query, k)]


def _hex(n):
    return f"0x{n:x}"


_HEXA = re.compile(r"0x[0-9a-fA-F]{5,}")
_NODEA = re.compile(r"\b[\w\-]+@([0-9a-fA-F]{4,})\b")


def _candidates(top):
    """every line of the shown passages that holds an address (0x... or name@address), with its document and page"""
    out, seen = [], set()
    for c in top:
        for ln in c["text"].splitlines():
            if _HEXA.search(ln) or _NODEA.search(ln):
                show = R.clean(ln)
                k = (c["doc"], c["page"], show)
                if k not in seen:
                    seen.add(k)
                    out.append({"doc": c["doc"], "page": c["page"], "line": show})
    return out[:40]


def _addr_of(line):
    m = _HEXA.search(line)
    if m:
        return int(m.group(0), 16), "written"
    m = _NODEA.search(line)
    return (int(m.group(1), 16), "node") if m else (None, None)


def _judge(line, cdef, o):
    """is this line the controller's own block, for this controller? -> (ok, why not)"""
    if not re.search(cdef["core_hint"], line, re.I):
        return False, "the line is not the controller's own block (for example a PHY or another block)"
    so = comp.ordinal_of(line)
    if so is not None and so != o:
        return False, "the line belongs to a different controller"
    if so is None and o != 0:
        return False, "the line does not say which controller it is"
    return True, ""


def _node_addr(node):
    m = re.search(r"@([0-9a-fA-F]+)$", node or "")
    return int(m.group(1), 16) if m else None


def _node_differs(got):
    na = _node_addr(got.get("node"))
    return na is not None and na != got["addr"]


def _node_note(got):
    if _node_differs(got):
        return f"the document's own node name ({got['node']}) gives a different address than the table; check which is right"
    return ""


def _ai_address(ds, cdef, o, use_ai):
    """search the documents for a controller's base address. With AI on: rewrite the question, collect the candidate lines of the best passages,
    let the AI pick one, and let Python read the number and judge the line. -> (found or None, what was searched)"""
    q = cdef["address_question"].format(ordinal=comp.NAMES[o] if o < len(comp.NAMES) else str(o + 1))
    rec = {"question": q, "queries": [], "pages": [], "result": "not read"}
    got = None
    qs = [q, " ".join(cdef["core_hint"].split("|")) + " address"] + ([cdef["address_terms"]] if cdef.get("address_terms") else [])     # the component's own block words, whatever the AI rewrites
    if use_ai:
        rw = dts_ai.run("doc_queries", {"question": q}, True)
        if rw.get("status") == "ok":
            qs += rw["queries"]
            rec["queries"] = rw["queries"]
    idx = X.Index([c for _i, d in ds for c in d["chunks"]])
    seen, top = set(), []
    for qq in qs:
        for c in idx.search(qq, 6):
            k = (c["doc"], c["page"], c["text"][:80])
            if k not in seen:
                seen.add(k)
                top.append(c)
    top = top[:10]
    rec["pages"] = [f"{c['doc']} p{c['page']}" for c in top]
    if not use_ai:
        rec["result"] = "AI is off: type it, or switch AI on to search the passages"
        return got, rec
    cands = _candidates(top)
    rec["result"] = f"{len(cands)} candidate line(s); " + ("the AI found none" if not cands else "")
    if not cands:
        return got, rec
    ans = dts_ai.run("doc_pick", {"question": q, "cands": cands}, True)
    if ans.get("status") != "ok":
        rec["result"] = ans.get("note") or "not found"
        return got, rec
    c = cands[ans["pick"]]
    ok, why = _judge(c["line"], cdef, o)
    addr, how = _addr_of(c["line"])
    if not ok or addr is None:
        rec["result"] = "the AI's pick was rejected: " + (why or "no address on the line")
        return got, rec
    got = {"addr": addr, "doc": c["doc"], "page": c["page"], "quote": c["line"], "source": "ai", "how": how}
    rec["result"] = "read by AI (it picked the line, Python read the number)" + ("; the address comes from the node name, check it against the figure on that page" if how == "node" else "")
    return got, rec


def ai_test(component, doc_ids, sid=DEFAULT_SID):
    with _ai_slot():
        return _ai_test(component, doc_ids, sid)


def _ai_test(component, doc_ids, sid):
    """How good is the AI on these documents? Python's exact table reading is the answer key: the AI is asked for the same things without seeing it.
    Also checks that it invents nothing on pages without a table. Nothing from the documents is stored."""
    import time
    if component not in comp.COMPONENTS:
        raise ValueError(f"Unknown component '{component}'.")
    cdef = comp.COMPONENTS[component]
    ds = _docs(doc_ids, sid)
    t0, calls = time.time(), 0
    tables, quiet, addr = [], [], []
    for did, d in ds:
        bypage = {}
        for t in R.interrupt_tables(d["pages"]):
            bypage.setdefault(t["page"], set()).update((r["name"], r["number"]) for r in t["rows"])
        for pg, key in sorted(bypage.items()):
            r = dts_ai.run("doc_facts", {"text": d["pages"][pg - 1], "page": pg}, True)
            calls += 1
            if r.get("status") != "ok":
                return {"ok": False, "note": r.get("note") or "the AI is not available", "calls": calls}
            got = {(f["name"], f["number"]) for f in r["facts"]}
            tables.append({"doc": d["name"], "page": pg, "key": len(key), "found": len(key & got), "extra": sorted(f"{n} {v}" for n, v in got - key),
                           "missed": sorted(f"{n} {v}" for n, v in key - got), "dropped": r["dropped"]})
        # pages with no table but with numbers: the AI should list nothing
        cand = sorted((p for p in range(1, len(d["pages"]) + 1) if p not in bypage), key=lambda p: -len(re.findall(r"\d+", d["pages"][p - 1])))[:3]
        for pg in cand:
            r = dts_ai.run("doc_facts", {"text": d["pages"][pg - 1], "page": pg}, True)
            calls += 1
            if r.get("status") == "ok":
                quiet.append({"doc": d["name"], "page": pg, "invented": sorted(f"{f['name']} {f['number']}" for f in r["facts"]), "dropped": r["dropped"]})
    hint = re.compile(cdef["core_hint"], re.I)
    seen = set()
    for did, d in ds:
        for e in R.memory_map(d["pages"]):
            o = comp.ordinal_of(e["name"])
            if o is None or o in seen or not hint.search(e["name"] + " " + e["node"]):
                continue
            seen.add(o)
            got, rec = _ai_address(ds, cdef, o, True)
            calls += 2
            addr.append({"controller": f"{cdef['prefix']}{o}", "key": hex(e["addr"]), "ai": hex(got["addr"]) if got else None, "right": bool(got and got["addr"] == e["addr"]), "result": rec["result"]})
    kt, kf = sum(t["key"] for t in tables), sum(t["found"] for t in tables)
    return {"ok": True, "calls": calls, "seconds": round(time.time() - t0, 1), "tables": tables, "quiet": quiet, "address": addr,
            "score": {"rows_found": f"{kf} of {kt}", "extra_on_table_pages": sum(len(t["extra"]) for t in tables), "dropped_by_python": sum(t["dropped"] for t in tables) + sum(q["dropped"] for q in quiet),
                      "invented_on_quiet_pages": sum(len(q["invented"]) for q in quiet), "addresses_right": f"{sum(1 for a in addr if a['right'])} of {len(addr)}"}}


def read(component, doc_ids, use_ai=True, sid=DEFAULT_SID):
    if not use_ai:
        return _read(component, doc_ids, use_ai, sid)
    with _ai_slot():
        return _read(component, doc_ids, use_ai, sid)


def _read(component, doc_ids, use_ai, sid):
    """-> {spec, items, notes, searched}. items: one per value with doc, page, quote and how it was read ('table' or 'ai')."""
    if component not in comp.COMPONENTS:
        raise ValueError(f"Unknown component '{component}'.")
    cdef = comp.COMPONENTS[component]
    ds = _docs(doc_ids, sid)
    items, notes, searched, byid = [], [], [], {}
    ctrl_seen = []

    def put(it):
        old = byid.get(it["id"])
        if old is None:
            byid[it["id"]] = it
            items.append(it)
        elif old["value"] != it["value"]:
            old["conflict"] = f"{it['doc']} (page {it['page']}) says {it['doc_number'] if 'doc_number' in it else _hex(it['value'])}"
            old["review"] = True

    for did, d in ds:
        tabs = R.interrupt_tables(d["pages"])
        from_page = next(((t["offset"], t["page"]) for t in tabs if t["offset"] is not None), None)
        for t in tabs:
            o = comp.ordinal_of(t["title"])
            if o is None and len(tabs) == 1:
                o = 0
            if o is None:
                notes.append(f"{d['name']} page {t['page']}: the table '{t['title']} Controller Interrupts' has no primary/secondary word, so it was not used.")
                continue
            cname = f"{cdef['prefix']}{o}"
            if o not in ctrl_seen:
                ctrl_seen.append(o)
            for r in t["rows"]:
                if r["name"] in cdef["skip"]:
                    continue
                key = cdef["rename"].get(r["name"], r["name"])
                off, inherited = t["offset"], False
                if off is None and from_page:
                    off, inherited = from_page[0], True
                put({"id": f"{cname}.{key}", "controller": cname, "key": key, "kind": "intr", "doc_name": r["name"], "doc_number": r["number"],
                     "offset": off, "value": r["number"] + (off or 0), "doc": d["name"], "page": t["page"], "quote": r["line"], "source": "table",
                     "review": off is None or inherited,
                     "note": ("this page does not say whether its numbers include the interrupt offset; the number is used as written" if off is None
                              else f"this page has no offset note; the one on page {from_page[1]} of the same document is used" if inherited else "")})

    hint = re.compile(cdef["core_hint"], re.I)
    for o in sorted(ctrl_seen):
        cname = f"{cdef['prefix']}{o}"
        got = None
        for did, d in ds:
            for e in R.memory_map(d["pages"]):
                if hint.search(e["name"] + " " + e["node"]) and comp.ordinal_of(e["name"]) == o:
                    got = {"addr": e["addr"], "doc": d["name"], "page": e["page"], "quote": e["line"], "source": "table", "node": e["node"]}
                    break
            if got:
                break
        if not got:
            got, rec = _ai_address(ds, cdef, o, use_ai)
            searched.append(rec)
        if got:
            put({"id": f"{cname}.{cdef['core_key']}", "controller": cname, "key": cdef["core_key"], "kind": "loc", "value": got["addr"], "doc": got["doc"],
                 "page": got["page"], "quote": got["quote"], "source": got["source"], "review": got["source"] == "ai" or _node_differs(got), "note": _node_note(got) if got["source"] == "table" else ("read by AI; the address is the node name's, check it against the figure on that page" if got.get("how") == "node" else "read by AI: it picked this line, and Python read the number from it")})
        else:
            notes.append(f"{cname}: the base address was not read from the documents; type it in your values.")

    mapped = {}
    for did, d in ds:
        for e in R.memory_map(d["pages"]):
            o = comp.ordinal_of(e["name"])
            if o is not None and hint.search(e["name"] + " " + e["node"]) and o not in ctrl_seen and o not in mapped:
                mapped[o] = (d["name"], e["page"])
    for o in sorted(mapped):
        notes.append(f"{cdef['prefix']}{o} is listed in the memory map of {mapped[o][0]} (page {mapped[o][1]}), but no interrupt table in the documents covers it, "
                     "so nothing was read for it. Add the document that has its table, or type its values.")
    spec = []
    for o in sorted(ctrl_seen):
        cname = f"{cdef['prefix']}{o}"
        its = [i for i in items if i["controller"] == cname]
        spec.append(f"[{cname}]")
        for i in sorted(its, key=lambda x: (x["kind"] != "loc", 0)):
            spec.append(f"{i['key']} = {_hex(i['value'])}, size=any" if i["kind"] == "loc" else f"{i['key']} = {i['value']}")
        spec.append("")
    return {"ok": True, "component": component, "spec": "\n".join(spec).strip() + ("\n" if spec else ""), "items": items, "notes": notes, "searched": searched,
            "docs": [{"doc_id": i, "name": d["name"]} for i, d in ds]}
