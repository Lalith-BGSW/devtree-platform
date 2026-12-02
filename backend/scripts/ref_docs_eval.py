"""Score what Python reads from a reference document against a vendor DTS folder (the answer key).
usage: python scripts/ref_docs_eval.py <doc.pdf> <dts folder> <base file name> [pdc_offset]
Nothing from the documents or the folder is stored; this only prints."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ref_docs as R, linux_usb_check as L

pdf, folder, base = sys.argv[1:4]
pdc = int(sys.argv[4]) if len(sys.argv) > 4 else 512
files = {}
for root, _d, fs in os.walk(folder):
    for f in fs:
        if f.lower().endswith((".dts", ".dtsi", ".dtso")):
            p = os.path.join(root, f)
            files[os.path.relpath(p, folder).replace("\\", "/")] = open(p, errors="replace").read()
pg = R.pages(pdf)
tabs, mm = R.interrupt_tables(pg), R.memory_map(pg)
spec = []
for i, t in enumerate(tabs):
    off = t["offset"] if t["offset"] is not None else 0
    node = f"ssusb@" if False else None
    blk = [f"[USB{i}]"]
    ent = next((e for e in mm if "DWC_USB3" in e["name"] and ("PRI" in e["name"] if i == 0 else "2ND" in e["name"])), None)
    if ent:
        blk.append(f"core_base = 0x{ent['addr']:x}, 0x100000")
    for r in t["rows"]:
        if r["name"] == "sps":
            continue
        blk.append(f"{'dwc3' if r['name']=='irq' else r['name']} = {r['number'] + off}")
    spec.append("\n".join(blk))
res = L.run(files, base, "\n\n".join(spec) + "\n", pdc)
print("reached", len(res.get("reached", [])), "files;", res.get("summary"))
for it in res["items"]:
    print(f"  {it['label']:28} doc={it['data']:>12}  base={it['base']:>12}  {it['status']:8} {it['detail'][:70]}")
