"""AI help for the base-DTS check. The AI only reads, explains, proposes and warns. Python builds the facts it works from, and keeps an answer
only after checking it against those facts (a quote that must occur word for word, a name that must be on the list it was given, a number that
must occur in the text it was shown). Nothing here writes a file. Every task works with the AI off: the Python part is returned alone.
Feature name: generic_draft (already in LLM_FEATURES)."""
from __future__ import annotations

import json
import re

from app import llm_client
from app import qnx_pass as qp

FEATURE = "generic_draft"
MAX_CHARS = 14000


def _why() -> str:
    return ("AI is switched off" if not _ENABLED else "AI is not configured (set LLM_API_KEY and LLM_DEPLOYMENT in backend/.env)" if not llm_client.is_configured()
            else f"AI is unavailable: the '{FEATURE}' feature is not enabled in LLM_FEATURES")


_ENABLED = True      # set per request: the person's "Use AI" switch


def _ask(system: str, user: str, max_tokens=900):
    """-> (parsed dict or None, note). Never raises."""
    client = llm_client.get_client(FEATURE) if _ENABLED else None
    if client is None and not _ENABLED:
        return None, "AI is switched off (not enabled for this request)"
    if client is None:
        return None, _why()
    try:
        resp = client.chat.completions.create(messages=[{"role": "system", "content": system}, {"role": "user", "content": user[:MAX_CHARS]}],
                                              temperature=0.0, max_tokens=max_tokens)
    except llm_client.LLMError as e:
        return None, str(e)
    raw = resp.choices[0].message.content or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except ValueError:
        data = None
    return (data, "") if isinstance(data, dict) else (None, "the AI did not return usable JSON")


def _off(note: str) -> bool:
    return "not configured" in note or "not enabled" in note or "switched off" in note


def _sq(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
                                          "eighteen nineteen twenty".split())}


def _nums(s: str) -> set:
    out = {_WORDS[w] for w in re.findall(r"[a-z]+", str(s).lower()) if w in _WORDS}
    for t in re.findall(r"0x[0-9a-fA-F]+|\d+", str(s)):
        out.add(str(int(t, 16)) if t.lower().startswith("0x") else str(int(t)))
    return out


# ---------------------------------------------------------------- 1. plain-language summary
def py_summary(res: dict) -> str:
    sm, v = res.get("summary") or {}, res.get("verify") or {}
    items = res.get("items") or []
    held = [i for i in items if i.get("held") or str(i.get("detail", "")).startswith("waiting for your OK")]
    held_wrong = sum(1 for i in held if i.get("status") == "wrong")
    held_missing = sum(1 for i in held if i.get("status") == "missing")
    parts = [f"{sm.get('ok', 0)} item(s) already match your data"]
    if sm.get("wrong", 0) - held_wrong > 0:
        parts.append(f"{sm['wrong'] - held_wrong} had a wrong value")
    added = sum(1 for i in items if i.get("status") == "missing" and str(i.get("detail", "")).startswith("added"))
    left = sm.get("missing", 0) - added - held_missing
    if added:
        parts.append(f"{added} item(s) were not in the files and have been added")
    if left > 0:
        parts.append(f"{left} not found and not added yet")
    if sm.get("decision"):
        parts.append(f"{sm['decision']} need your decision")
    if held:
        parts.append(f"{len(held)} change(s) from your documents are waiting for your OK and have not been applied")
    s = ", ".join(parts) + "."
    what = "everything that was applied matches" if held else "everything matches"
    s += " After the changes the files were read again: " + (what + "." if v.get("ok") else "not everything matches yet (" + ", ".join((v.get("pending") or [])[:6]) + ").")
    mi = res.get("missing_includes") or []
    if mi:
        s += " File not found: " + ", ".join(f"{m['include']} (from {m['file']})" for m in mi[:5]) + "."
    return s


def summary(res: dict) -> dict:
    base = py_summary(res)
    facts = base + "\n" + "\n".join(f"- {i['label']}: {i['status']}" + (f" ({i['detail']})" if i.get("detail") else "") for i in (res.get("items") or [])[:40])
    data, note = _ask("You explain the result of a device-tree check to an engineer in 2 to 4 plain sentences. Use ONLY the facts given. "
                      "Do not add numbers, names or advice that are not in the facts. Answer JSON only: {\"text\":\"...\"}", facts, 400)
    if not data:
        return {"status": "off" if _off(note) else "error", "python": base, "text": "", "note": note}
    text = str(data.get("text") or "").strip()
    extra = _nums(text) - _nums(facts)
    if not text or extra:
        return {"status": "dropped", "python": base, "text": "", "note": "the AI wording used numbers that are not in the result, so it was dropped"}
    return {"status": "ok", "python": base, "text": text, "note": ""}


# ---------------------------------------------------------------- 2. review of the changes
def review(diffs: dict, items=None) -> dict:
    joined = "\n".join(f"### {f}\n{d}" for f, d in diffs.items())
    if not diffs:
        return {"status": "none", "concerns": [], "note": "nothing was changed, so there is nothing to review"}
    data, note = _ask("You review a diff of device-tree files that a tool changed to match engineer-supplied data. List only real concerns: "
                      "something that looks inconsistent, risky, or not what the data asked for. For each give 'file', 'quote' (a short phrase copied "
                      "EXACTLY from the diff) and 'concern' (one sentence). No quote means the concern is dropped. If nothing is wrong return an empty list. "
                      "Answer JSON only: {\"concerns\":[{\"file\":\"..\",\"quote\":\"..\",\"concern\":\"..\"}]}", joined, 900)
    if not data:
        return {"status": "off" if _off(note) else "error", "concerns": [], "note": note}
    keep, dropped = [], 0
    for c in data.get("concerns") or []:
        if not isinstance(c, dict):
            continue
        f, q, t = str(c.get("file") or ""), str(c.get("quote") or ""), str(c.get("concern") or "")
        if f in diffs and q and _sq(q) in _sq(diffs[f]) and t:
            keep.append({"file": f, "quote": q, "concern": t})
        else:
            dropped += 1
    return {"status": "ok", "concerns": keep, "note": f"{dropped} remark(s) dropped because their quote is not in the diff" if dropped else ""}


# ---------------------------------------------------------------- 3. gaps: nodes in the linked files that have no data
def gaps(inventory: list, covered: list) -> dict:
    cov = {c.upper() for c in covered}
    left = [n for n in inventory if (n.get("label") or "").upper() not in cov][:60]
    out = {"status": "none" if not left else "python", "nodes": left, "hints": [], "note": ""}
    if not left:
        return out
    listing = "\n".join(f"{n.get('label') or n['name']} | compatible: {n['compatible']} | {n['file']}" for n in left)
    data, note = _ask("These device-tree nodes exist in the linked files but the engineer gave no data for them. For up to 12 that look like a "
                      "peripheral worth checking (not clocks, regulators or memory), give 'label', 'component' (a short name such as UART or SPI) and "
                      "'quote' (the compatible string copied EXACTLY). Answer JSON only: {\"hints\":[{\"label\":\"..\",\"component\":\"..\",\"quote\":\"..\"}]}", listing, 700)
    if not data:
        out["note"] = note
        return out
    by = {(n.get("label") or n["name"]): n for n in left}
    for h in data.get("hints") or []:
        if isinstance(h, dict) and str(h.get("label")) in by and h.get("quote") and _sq(h["quote"]) in _sq(by[h["label"]]["compatible"]):
            out["hints"].append({"label": h["label"], "component": str(h.get("component") or "")[:30], "quote": h["quote"]})
    out["status"] = "ok"
    return out


# ---------------------------------------------------------------- 4. matching names
def match_names(unmatched: list, candidates: list) -> dict:
    """unmatched: [{name, addr}]; candidates: [{label, addr, file}]. Address matches first (Python); the AI only gets what is left."""
    pairs, left = {}, []
    by_addr = {}
    for c in candidates:
        if c.get("addr") is not None:
            by_addr.setdefault(c["addr"], []).append(c)
    for u in unmatched:
        hit = by_addr.get(u.get("addr")) or []
        if len(hit) == 1:
            pairs[u["name"]] = {"label": hit[0]["label"], "why": f"same core_base address 0x{u['addr']:x}", "by": "python"}
        else:
            left.append(u)
    if not left or not candidates:
        return {"status": "python", "pairs": pairs, "note": ""}
    labels = [c["label"] for c in candidates]
    data, note = _ask("Match each engineer name to ONE controller label from the list, using only the names given. If it is not clear, leave it out. "
                      "Answer JSON only: {\"pairs\":[{\"name\":\"..\",\"label\":\"..\",\"why\":\"..\"}]}",
                      "NAMES: " + json.dumps([u["name"] for u in left]) + "\nLABELS: " + json.dumps(labels), 500)
    if data:
        for p in data.get("pairs") or []:
            if isinstance(p, dict) and p.get("label") in labels and p.get("name") in [u["name"] for u in left]:
                pairs[p["name"]] = {"label": p["label"], "why": str(p.get("why") or "")[:120], "by": "ai"}
    return {"status": "ok" if data else "python", "pairs": pairs, "note": note if not data else ""}


# ---------------------------------------------------------------- 5. datasheet text -> value lines
def values_from_text(text: str) -> dict:
    data, note = _ask("Turn pasted datasheet text into value lines for ONE or more controllers. Format: a header line [NAME], then 'name = address, size' for a "
                      "register block (hex), 'name = N' for an interrupt number, or 'name = pdc N' for a PDC interrupt. Use ONLY numbers that appear in "
                      "the text. Answer JSON only: {\"spec\":\"[USB0]\\ncore_base = 0x..., 0x...\"}", text, 900)
    if not data:
        return {"status": "off" if _off(note) else "error", "spec": "", "dropped": [], "problems": [], "note": note}
    allowed = _nums(text)
    keep, dropped = [], []
    for line in str(data.get("spec") or "").splitlines():
        t = line.strip()
        if not t:
            continue
        if t.startswith("["):
            keep.append(t)
        elif "=" in t and _nums(t.split("=", 1)[1]) <= allowed:
            keep.append(t)
        else:
            dropped.append(t)
    spec = "\n".join(keep)
    _c, problems = qp.parse(spec)
    return {"status": "ok", "spec": spec, "dropped": dropped, "problems": [{"level": a, "message": b} for a, b in problems],
            "note": (f"{len(dropped)} line(s) dropped: a number in them is not in the pasted text" if dropped else "")}


# ---------------------------------------------------------------- 6. tie-break for placement
def pick_place(label: str, options: list) -> dict:
    if len(options) < 2:
        return {"status": "none", "file": "", "why": ""}
    data, note = _ask("Pick the best file to add one missing item to, from the options only. Prefer the file that already holds related items. "
                      "Answer JSON only: {\"file\":\"..\",\"why\":\"..\"}", f"ITEM: {label}\nOPTIONS: " + json.dumps(options), 300)
    if data and data.get("file") in options:
        return {"status": "ok", "file": data["file"], "why": str(data.get("why") or "")[:160]}
    return {"status": "off" if note else "none", "file": "", "why": "", "note": note}


# ---------------------------------------------------------------- 7. reference documents: search words and an address with its quote
def _show(t: str) -> str:
    from app import ref_docs
    return ref_docs.clean(t)


def doc_facts(text: str, page) -> dict:
    """AI lists the interrupts written on one page. Python keeps a fact only when its quote is on the page word for word and the quote holds the name and the number."""
    data, note = _ask("List every interrupt (name and number) written in the tables of this page, as written. Answer JSON only: "
                      "{\"facts\":[{\"name\":\"..\",\"number\":123,\"quote\":\"the exact line\"}]}. Use {\"facts\":[]} when the page has none.", f"PAGE {page}\n{text}", 900)
    if not data:
        return {"status": "off" if _off(note) else "error", "facts": [], "dropped": 0, "note": note}
    keep, dropped = [], 0
    for f in data.get("facts") or []:
        try:
            name, num, q = str(f["name"]).strip(), int(f["number"]), str(f["quote"]).strip()
        except (KeyError, TypeError, ValueError):
            dropped += 1
            continue
        if q and name and _sq(q) in _sq(text) and name.lower() in q.lower() and num in {int(x) for x in re.findall(r"\b\d{1,4}\b", q)}:
            keep.append({"name": name, "number": num, "quote": _show(q)})
        else:
            dropped += 1
    return {"status": "ok", "facts": keep, "dropped": dropped, "note": ""}


def doc_pick(question: str, cands: list) -> dict:
    """AI picks ONE numbered line. Python reads the number from the line itself and decides whether the line is acceptable."""
    if not cands:
        return {"status": "none", "note": "no candidate lines"}
    body = "\n".join(f"[{i}] {c.get('line', '')}" for i, c in enumerate(cands))
    data, note = _ask("Pick the ONE numbered line that is the register block of the controller itself that the question asks about (not a PHY, clock, "
                      "or another controller). If no line is it, answer {\"pick\":null}. JSON only: {\"pick\":3}", f"QUESTION: {question}\n\nLINES:\n{body}", 100)
    if not data:
        return {"status": "off" if _off(note) else "error", "note": note}
    if data.get("pick") is None:
        return {"status": "none", "note": "the AI found no line for it"}
    try:
        i = int(data["pick"])
        cands[i]
        if i < 0:
            raise IndexError
    except (KeyError, TypeError, ValueError, IndexError):
        return {"status": "dropped", "note": "the AI named a line that does not exist"}
    return {"status": "ok", "pick": i}


def doc_queries(question: str) -> dict:
    """AI rewrites a plain question into the words the document itself would use. Python keeps short plain strings only."""
    data, note = _ask("Rewrite one question about a hardware reference document into up to 3 short search queries that use the words, abbreviations and "
                      "section names the document itself would use. Answer JSON only: {\"queries\":[\"..\"]}", question, 200)
    if not data:
        return {"status": "off" if _off(note) else "error", "queries": [], "note": note}
    qs = []
    for q in data.get("queries") or []:
        q = re.sub(r"\s+", " ", str(q)).strip()
        if 3 <= len(q) <= 120 and q.lower() != question.lower() and q not in qs:
            qs.append(q)
    return {"status": "ok" if qs else "none", "queries": qs[:3], "note": ""}


def doc_answer(question: str, chunks: list) -> dict:
    """AI reads the passages and gives an address with the exact line it came from. Python keeps it only when the quote occurs in that passage
    word for word and the address is written in the quote."""
    if not chunks:
        return {"status": "none", "note": "no passages to read"}
    body = "\n\n".join(f"[{i}] ({c.get('doc', '')}, page {c.get('page', '?')})\n{c.get('text', '')}" for i, c in enumerate(chunks))
    data, note = _ask("Answer ONLY from the numbered passages. Give the hexadecimal address asked for, the number of the passage, and the exact line of that "
                      "passage that shows it. If the passages do not say, answer {\"found\":false}. JSON only: "
                      "{\"found\":true,\"chunk\":0,\"quote\":\"exact line\",\"address\":\"0x...\"}", f"QUESTION: {question}\n\nPASSAGES:\n{body}", 300)
    if not data:
        return {"status": "off" if _off(note) else "error", "note": note}
    if not data.get("found"):
        return {"status": "none", "note": "the AI did not find it in the passages"}
    try:
        idx = int(data.get("chunk"))
        c = chunks[idx]
        want = int(str(data.get("address")).strip(), 16)
    except (TypeError, ValueError, IndexError):
        return {"status": "dropped", "note": "the AI answer did not name a passage and an address"}
    quote = str(data.get("quote") or "").strip()
    if not quote or _sq(quote) not in _sq(c.get("text", "")):
        return {"status": "dropped", "note": "the AI's quote is not word for word in the passage"}
    if want not in {int(t, 16) for t in re.findall(r"0x[0-9a-fA-F]+", quote)}:
        return {"status": "dropped", "note": "the address is not written in the quoted line"}
    return {"status": "ok", "address": want, "chunk": idx, "quote": _show(quote), "doc": c.get("doc", ""), "page": c.get("page")}


def run(task: str, payload: dict, use_ai: bool = True) -> dict:
    global _ENABLED
    _ENABLED = bool(use_ai)
    try:
        return _run(task, payload or {})
    finally:
        _ENABLED = True


def _run(task: str, payload: dict) -> dict:
    if task == "summary":
        return summary(payload.get("result") or {})
    if task == "review":
        return review(payload.get("diffs") or {}, payload.get("items"))
    if task == "gaps":
        return gaps(payload.get("inventory") or [], payload.get("covered") or [])
    if task == "names":
        return match_names(payload.get("unmatched") or [], payload.get("candidates") or [])
    if task == "values":
        return values_from_text(str(payload.get("text") or ""))
    if task == "doc_pick":
        return doc_pick(str(payload.get("question") or ""), list(payload.get("cands") or []))
    if task == "doc_facts":
        return doc_facts(str(payload.get("text") or ""), payload.get("page", "?"))
    if task == "doc_queries":
        return doc_queries(str(payload.get("question") or ""))
    if task == "doc_answer":
        return doc_answer(str(payload.get("question") or ""), list(payload.get("chunks") or []))
    if task == "place":
        return pick_place(str(payload.get("label") or ""), list(payload.get("options") or []))
    return {"status": "error", "note": f"unknown task '{task}'"}
