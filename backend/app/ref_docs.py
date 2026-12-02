"""Reference documents (PDF or text): read the pages, then pull values out of regular tables with plain Python.
Every value carries its page and the exact line it came from, so it can be shown and re-checked.
Nothing here names a SoC, a board or a component: headings and row shapes are read as they come."""
import re, subprocess, shutil, unicodedata

_HEAD = re.compile(r"^\s*([A-Z][\w\- ]*?)\s+Controller Interrupts\s*$", re.M)
_ROW = re.compile(r"^\s*([a-z][a-z0-9_]*)\s+(\d{1,4})(?=\s{2,}|\s*$)")
_OFFSET = re.compile(r"do(?:es)? not include the offset[^.]*?\(offset of (\d+)\)", re.I | re.S)
_MAP = re.compile(r"^\s*0x([0-9A-Fa-f]{8})\s+(\S+)(?:\s{2,}(\S.*?))?\s*$")
_NODE = re.compile(r"\b([\w\-]+@[0-9a-fA-F]+)\b")


def clean(text):
    """text for showing: PDF icons and other private-use or control characters are dropped, whitespace runs are shortened"""
    keep = "".join(ch for ch in str(text) if ch in "\t " or unicodedata.category(ch) not in ("Co", "Cn", "Cc", "Cs"))
    return re.sub(r"\s{2,}", "   ", keep.strip())


def pages(source):
    """list of page texts from a PDF path (pdftotext -layout) or from plain text (pages split by a form feed)"""
    if isinstance(source, str) and source.lower().endswith(".pdf"):
        if not shutil.which("pdftotext"):
            raise RuntimeError("pdftotext is not installed on this machine")
        out = subprocess.run(["pdftotext", "-layout", source, "-"], capture_output=True, text=True, check=True).stdout
        return out.split("\f")
    return str(source).split("\f")


def interrupt_tables(pgs):
    """[{title, page, offset, rows:[{name, number, line}]}] for every 'X Controller Interrupts' table.
    offset is read from the page's own note ('numbers do not include the offset ... (offset of 32)'), or None when the page says nothing."""
    out = []
    for pi, text in enumerate(pgs):
        heads = list(_HEAD.finditer(text))
        flat = re.sub(r"\s+", " ", text)
        mo = _OFFSET.search(flat)
        for k, h in enumerate(heads):
            end = heads[k + 1].start() if k + 1 < len(heads) else len(text)
            rows = []
            for ln in text[h.end():end].splitlines():
                m = _ROW.match(ln)
                if m:
                    rows.append({"name": m.group(1), "number": int(m.group(2)), "line": clean(ln)})
            if rows:
                out.append({"title": h.group(1).strip(), "page": pi + 1, "offset": int(mo.group(1)) if mo else None, "rows": rows})
    return out


def memory_map(pgs):
    """[{addr, name, node, size, page, line}] from lines like '0x0A600000  NAME  node@a600000'.
    size is the gap up to the next 'Unused' line above it, and None when the document gives no end."""
    ents = []
    for pi, text in enumerate(pgs):
        for ln in text.splitlines():
            m = _MAP.match(ln)
            if not m:
                continue
            rest = (m.group(3) or "")
            n = _NODE.search(ln)
            ents.append({"addr": int(m.group(1), 16), "name": m.group(2), "node": n.group(1) if n else "", "size": None, "page": pi + 1, "line": clean(ln)})
    for i, e in enumerate(ents):
        if i > 0 and ents[i - 1]["name"] == "Unused" and ents[i - 1]["page"] == e["page"] and ents[i - 1]["addr"] > e["addr"]:
            e["size"] = ents[i - 1]["addr"] - e["addr"]
    return ents
