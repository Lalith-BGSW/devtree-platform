"""Search inside reference documents: split pages into chunks that remember where they came from, then rank them with BM25.
Pure Python, no service needed. An embedding model can be added later as a second ranking; this one already finds exact names and numbers.
Nothing here is specific to a SoC, a component or a document."""
import math, re
from collections import Counter

_TOK = re.compile(r"[a-z0-9_@\-]+")
_HEX = re.compile(r"0x0*([0-9a-f]+)", re.I)


def _stem(w):
    if len(w) > 4 and w.endswith("sses"):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def tokens(text):
    """lowercase words; an identifier like pwr_event_irq also yields pwr, event, irq; 0x0A600000 -> a600000; ssusb@a600000 -> ssusb, a600000"""
    text = _HEX.sub(lambda m: m.group(1), text.lower())
    out = []
    for w in _TOK.findall(text):
        out.append(_stem(w))
        for p in re.split(r"[_@\-]", w):
            if p and p != w:
                out.append(_stem(p))
    return out


def chunk_pages(pgs, doc, size=900, overlap=200):
    """[{doc, page, text}] with windows of about `size` characters that start on a line boundary; a heading stays with its table"""
    out = []
    for pi, text in enumerate(pgs):
        lines = [l.rstrip() for l in text.splitlines() if l.strip()]
        head = next((l.strip() for l in lines if not re.match(r"\s*(PAGE\s+\d+|\d+\s*$)", l, re.I) and len(l.strip()) > 6), "")
        buf, n = [], 0
        for l in lines:
            buf.append(l)
            n += len(l) + 1
            if n >= size:
                out.append({"doc": doc, "page": pi + 1, "head": head, "text": "\n".join(buf)})
                keep, k = [], 0
                for b in reversed(buf):
                    k += len(b) + 1
                    keep.insert(0, b)
                    if k >= overlap:
                        break
                buf, n = keep, sum(len(b) + 1 for b in keep)
        if buf and (not out or out[-1]["page"] != pi + 1 or "\n".join(buf) != out[-1]["text"][-len("\n".join(buf)):]):
            out.append({"doc": doc, "page": pi + 1, "head": head, "text": "\n".join(buf)})
    return out


class Index:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self.tf = [Counter(tokens(c.get("head", "") + " " + c["text"])) for c in chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 0
        df = Counter()
        for t in self.tf:
            df.update(t.keys())
        n = len(chunks)
        self.idf = {w: math.log(1 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}

    def search(self, query, k=5, docs=None):
        """top k chunks for the query, best first; docs restricts the search to some documents (a component's own files)"""
        q = [w for w in tokens(query) if w in self.idf]
        scored = []
        for i, c in enumerate(self.chunks):
            if docs is not None and c["doc"] not in docs:
                continue
            tf, s = self.tf[i], 0.0
            for w in q:
                f = tf.get(w, 0)
                if f:
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / (self.avg or 1)))
            if s > 0:
                scored.append((s, i))
        scored.sort(reverse=True)
        return [{**self.chunks[i], "score": round(s, 3)} for s, i in scored[:k]]
