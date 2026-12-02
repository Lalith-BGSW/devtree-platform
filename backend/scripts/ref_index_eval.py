"""Does search put the page that holds the answer in the top results?  (a test of retrieval alone, before any AI answers anything)
usage: python scripts/ref_index_eval.py <doc.pdf> [<doc.pdf> ...]   (the documents are read, never stored)
A question counts as found at k when one of the top k chunks contains the expected text."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ref_docs as R, ref_index as X

# (words of the document name that pick the questions, question, regex the right chunk must contain)
Q = [
 ("SM8150", "which interrupt is the main wake-up handler of the primary USB controller", r"pwr_event_irq\s+130"),
 ("SM8150", "main USB interrupt number for the secondary controller", r"irq\s+138"),
 ("SM8150", "DP change wake-up interrupt of the secondary controller", r"dp_hs_phy_irq\s+491"),
 ("SM8150", "LFPS detection interrupt of the primary controller", r"ss_phy_irq\s+486"),
 ("SM8150", "do the listed interrupt numbers include an offset", r"offset of 32"),
 ("SM8150", "base address of the primary USB controller", r"0x0A600000\s+USB3_PRI_DWC_USB3"),
 ("SM8150", "base address of the secondary USB controller", r"0x0A800000\s+USB3_2ND_DWC_USB3"),
 ("SM8150", "address of the high speed USB2 PHY", r"0x088E2000\s+USB2PHY_CM_DWC_USB2"),
 ("SA6155", "which interrupt is the main wake-up handler of the primary USB controller", r"pwr_event_irq\s+130"),
 ("SA6155", "interrupt for DP and DM changes", r"hs_phy_irq\s+131"),
 ("SA6155", "LFPS detection interrupt number", r"ss_phy_irq\s+607"),
 ("SA6155", "main USB interrupt that handles all controller events", r"\birq\s+133"),
 ("SA6155", "do the listed interrupt numbers include an offset", r"offset of 32"),
 ("Implementation", "which handler services the main interrupt of the DWC3 controller", r"dwc3_interrupt\(\)"),
 ("Implementation", "usb-phy property in the device tree of the dwc3 node", r"usb-phy\s*=\s*<&hsphy0>"),
 ("Implementation", "USB wake-up interrupts routed to the PMIC", r"wake-up interrupts \(ID rising"),
]
docs = {}
chunks = []
for p in sys.argv[1:]:
    name = os.path.basename(p)
    key = next((k for k in ("SM8150", "SA6155", "Implementation") if k.lower() in name.lower().replace("_", " ").replace("-", " ")), name)
    docs[key] = name
    chunks += X.chunk_pages(R.pages(p), key)
print(f"{len(chunks)} chunks from {len(docs)} documents")
idx = X.Index(chunks)
for title, scope in (("each question searches only its own document (a component's own slot)", True), ("everything in one pool", False)):
    hits = {1: 0, 3: 0, 5: 0}
    miss, n = [], 0
    for key, q, rx in Q:
        if key not in docs:
            continue
        n += 1
        res = idx.search(q, 5, docs={key} if scope else None)
        rank = next((i + 1 for i, c in enumerate(res) if re.search(rx, c["text"])), None)
        for k in hits:
            if rank and rank <= k:
                hits[k] += 1
        if not rank:
            miss.append(q)
    print(f"\n{title}\n  found in top 1: {hits[1]}/{n}   top 3: {hits[3]}/{n}   top 5: {hits[5]}/{n}")
    for q in miss:
        print("  missed:", q)
