"""Reference documents end to end on made-up text and a fake model: reading, evidence, the AI guard, review-by-default, forgetting."""
import json, os, sys
from types import SimpleNamespace
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ref_flow as F, dts_ai as A, llm_client, linux_usb_check as L, components as C

FAILS = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: FAILS.append(name + (" " + str(info) if info else ""))

def fake(replies):
    """replies: list of answers handed out in order (the last one repeats)"""
    state = {"n": 0}
    def get_client(feature):
        def create(**kw):
            r = replies[min(state["n"], len(replies) - 1)]
            state["n"] += 1
            if callable(r):
                r = r(kw["messages"][-1]["content"])
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=r if isinstance(r, str) else json.dumps(r)))], usage={})
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    llm_client.get_client = get_client
    return state

DOC = """Memory map

   0x0A800000   BLK_2ND_DWC_USB3    ssusb@a800000
   0x0A60D941   Unused
   0x0A600000   BLK_PRI_DWC_USB3    ssusb@a600000
\f Primary USB Controller Interrupts
 wake_irq     489    wakes the system
 pwr_event_irq   130  power state
 irq           133    main interrupt
 sps           132    BAM timer

Note: The listed interrupt numbers do not include the offset added by the interrupt manager (offset of 32).
\f Secondary USB Controller Interrupts
 pwr_event_irq   135   power state
"""
NOMAP = DOC.split("\f", 1)[1]            # the same tables, but no memory map in the text
llm_client.get_client = lambda feature: None

# ---- ingest and Python-only reading
i1 = F.ingest("doc.txt", DOC.encode(), "USB")
check("ingest counts pages and tables", i1["pages"] == 3 and i1["tables"] == 2 and i1["component"] == "USB")
check("the same file ingested twice keeps one copy", F.ingest("doc.txt", DOC.encode(), "USB")["doc_id"] == i1["doc_id"])
r = F.read("USB", [i1["doc_id"]], use_ai=False)
ids = {i["id"]: i for i in r["items"]}
check("interrupts are read with the page's offset applied", ids["USB0.pwr_event_irq"]["value"] == 162 and ids["USB0.dwc3"]["value"] == 165 and not ids["USB0.dwc3"]["review"])
check("a table without its own offset note uses the document's, and is flagged", ids["USB1.pwr_event_irq"]["value"] == 167 and ids["USB1.pwr_event_irq"]["review"] and "page 2" in ids["USB1.pwr_event_irq"]["note"])
check("names are mapped by the component and skipped ones left out", "USB0.dwc3" in ids and not any("sps" in k for k in ids))
check("every value carries its page and the exact line", ids["USB0.dwc3"]["page"] == 2 and "133" in ids["USB0.dwc3"]["quote"] and ids["USB0.dwc3"]["doc"] == "doc.txt")
check("the base address comes from the memory map by its ordinal word", ids["USB0.core_base"]["value"] == 0xA600000 and ids["USB1.core_base"]["value"] == 0xA800000 and ids["USB0.core_base"]["source"] == "table")
check("the spec text is ready for the check", "[USB0]" in r["spec"] and "core_base = 0xa600000, size=any" in r["spec"] and "pwr_event_irq = 162" in r["spec"])
check("a page without an offset note is flagged for review", F.read("USB", [F.ingest("n.txt", b"Primary USB Controller Interrupts\n wake_irq   489   x\n", "USB")["doc_id"]], False)["items"][0]["review"])

# ---- no memory map: AI off says so; AI on collects candidate lines, the AI picks one, Python reads the number and judges the line
def pickline(prompt, marker=None, index=None):
    """what a reader does with numbered lines: name the one that holds the marker"""
    import re as _re
    if index is not None:
        return {"pick": index}
    for m in _re.finditer(r"^\[(\d+)\] (.*)$", prompt.split("LINES:", 1)[1], _re.M):
        if marker in m.group(2):
            return {"pick": int(m.group(1))}
    return {"pick": None}
def respond(marker=None, index=None, rewrite=("usb memory map",)):
    """a reader that rewrites questions and, when shown numbered lines, picks one"""
    return lambda p: pickline(p, marker, index) if "LINES:" in p else {"queries": list(rewrite)}
ADDR = "\n\f Address table\n   0x0A600000   some block   ssusb@a600000   primary USB controller register block\n   0x088E2000   hs phy block   qusb@88e2000   primary phy\n   0x0A800000   other block   ssusb@a800000   secondary USB controller register block\n"
n1 = F.ingest("nomap.txt", (NOMAP + ADDR).encode(), "USB")
r = F.read("USB", [n1["doc_id"]], use_ai=False)
check("without a memory map and with AI off the address is left to the person", "USB0.core_base" not in {i["id"] for i in r["items"]} and any("base address was not read" in n for n in r["notes"]) and "AI is off" in r["searched"][0]["result"])
fake([respond("ssusb@a600000   primary")])
r = F.read("USB", [n1["doc_id"]], use_ai=True)
ai = [i for i in r["items"] if i["id"] == "USB0.core_base"]
check("AI picks the line and Python reads the number from it", ai and ai[0]["source"] == "ai" and ai[0]["value"] == 0xA600000 and ai[0]["review"] and "0x0A600000" in ai[0]["quote"], r["searched"])
fake([respond("qusb@88e2000")])
r = F.read("USB", [n1["doc_id"]], use_ai=True)
check("a pick that is a PHY line, not the controller's own block, is rejected (the real failure seen on the server)", "USB0.core_base" not in {i["id"] for i in r["items"]} and "rejected" in r["searched"][0]["result"] and "PHY" in r["searched"][0]["result"], r["searched"])
fake([respond("ssusb@a800000")])
r = F.read("USB", [n1["doc_id"]], use_ai=True)
check("another controller's line is rejected for the primary controller", "USB0.core_base" not in {i["id"] for i in r["items"]} and "different controller" in r["searched"][0]["result"], r["searched"])
fake([respond(index=99)])
r = F.read("USB", [n1["doc_id"]], use_ai=True)
check("a line number that does not exist is dropped", "USB0.core_base" not in {i["id"] for i in r["items"]} and "does not exist" in r["searched"][0]["result"])
fake([lambda p: {"pick": None} if "LINES:" in p else {"queries": ["q"]}])
r = F.read("USB", [n1["doc_id"]], use_ai=True)
check("'none of these' leaves the address to the person", "USB0.core_base" not in {i["id"] for i in r["items"]} and r["ok"])
fake("not json at all")
r = F.read("USB", [n1["doc_id"]], use_ai=True)
check("an unusable AI answer leaves the item to the person", "USB0.core_base" not in {i["id"] for i in r["items"]} and r["ok"])
n2 = F.ingest("node.txt", (NOMAP + "\n\f USB Memory Addresses\n      ssusb@a600000\n").encode(), "USB")
fake([respond("ssusb@a600000")])
r = F.read("USB", [n2["doc_id"]], use_ai=True)
nd = [i for i in r["items"] if i["id"] == "USB0.core_base"]
check("an address that only exists as a node name is read, marked as the node name's", nd and nd[0]["value"] == 0xA600000 and "node name" in nd[0]["note"] and nd[0]["review"], r["searched"])
llm_client.get_client = lambda feature: None

# ---- search shows what the AI would be shown
s = F.search([n1["doc_id"]], "ssusb address", 2)
check("search returns passages with page numbers", s and "page" in s[0] and "ssusb" in s[0]["text"])

# ---- documents are forgotten on request, and a missing document is reported
F.forget([i1["doc_id"]])
try:
    F.read("USB", [i1["doc_id"]], False); gone = False
except KeyError:
    gone = True
check("a forgotten document is reported, not silently ignored", gone)
try:
    F.ingest("x.txt", b"hello", "NOPE"); bad = False
except ValueError:
    bad = True
check("an unknown component is refused", bad)
try:
    F.ingest("empty.txt", b"   ", "USB"); emp = False
except ValueError:
    emp = True
check("a file with no text is refused", emp)

# ---- review by default: what the document says is analysed but not applied until ticked
USBF = """&soc {
	usb0: ssusb@a600000 {
		reg = <0x0a600000 0x100000>;
		reg-names = "core_base";
		interrupts-extended = <&intc GIC_SPI 130 IRQ_TYPE_LEVEL_HIGH>, <&pdc 9 IRQ_TYPE_EDGE_RISING>;
		interrupt-names = "pwr_event_irq", "wake_irq";
		dwc3@a600000 { interrupts = <GIC_SPI 132 IRQ_TYPE_LEVEL_HIGH>; };
	};
};
"""
files = {"b.dts": '#include "u.dtsi"\n', "u.dtsi": USBF}
r2 = F.read("USB", [F.ingest("d2.txt", DOC.encode(), "USB")["doc_id"]], False)
spec = "\n".join(l for l in r2["spec"].splitlines() if not l.startswith("[USB1]")).split("[USB1]")[0]
spec = spec.split("\n\n")[0] + "\n"
res = L.run_reviewed(files, "b.dts", spec, 512, hold=[i["id"] for i in r2["items"] if i["controller"] == "USB0"])
rows = {i["id"]: i for i in res["items"]}
check("an unchanged value stays ok and a changed one is held", rows["USB0.pwr_event_irq"]["status"] == "ok" and rows["USB0.dwc3"]["status"] == "wrong" and rows["USB0.dwc3"]["held"])
check("held rows change no file", not any(f["changed"] for f in res["files"]) and "waiting for your OK" in rows["USB0.dwc3"]["detail"])
res = L.run_reviewed(files, "b.dts", spec, 512, hold=[i["id"] for i in r2["items"] if i["id"] != "USB0.dwc3"])
check("ticking one row applies only that one", res["verify"]["ok"] and "GIC_SPI 133" in "".join(f["text"] for f in res["files"] if f["changed"]))
check("a held row says what it would do, not that it did it", "would add" in "".join(i["detail"] for i in L.run_reviewed(files, "b.dts", "[USB0]\nextra_irq = 200\n", 512, hold=["USB0.extra_irq"])["items"] if i.get("held")) )
check("the address is compared without a size", rows["USB0.core_base"]["status"] == "ok" and rows["USB0.core_base"]["data"] == "0xa600000")

# ---- the AI self-test: Python's table reading is the answer key
import re as _re
ROW = _re.compile(r"^\s*([a-z][a-z0-9_]*)\s+(\d{1,4})(?=\s{2,}|\s*$)")
def reader(mode):
    def handler(prompt):
        if prompt.startswith("PAGE"):
            facts = [{"name": m.group(1), "number": int(m.group(2)), "quote": l.strip()} for l in prompt.splitlines() for m in [ROW.match(l)] if m]
            if mode == "lossy" and facts:
                facts = facts[1:]
            if mode == "liar":
                facts = facts + [{"name": "ghost_irq", "number": 999, "quote": "ghost_irq   999   not on the page"},
                                 {"name": facts[0]["name"], "number": facts[0]["number"] + 1, "quote": facts[0]["quote"]}] if facts else facts
            return {"facts": facts}
        if "LINES:" in prompt:
            return pickline(prompt, "BLK_PRI_DWC_USB3" if "primary" in prompt.split("LINES:")[0] else "BLK_2ND_DWC_USB3")
        return {"queries": ["usb memory map controller block"]}
    return handler
tid = F.ingest("t.txt", DOC.encode(), "USB")["doc_id"]
fake([reader("good")])
t = F.ai_test("USB", [tid])
check("self-test: a faithful reader finds every table row and invents nothing", t["ok"] and t["score"]["rows_found"] == "5 of 5" and t["score"]["extra_on_table_pages"] == 0 and t["score"]["invented_on_quiet_pages"] == 0, t["score"])
check("self-test: addresses are scored against the memory map", t["score"]["addresses_right"] == "2 of 2" and all(a["right"] for a in t["address"]), t["address"])
fake([reader("lossy")])
t = F.ai_test("USB", [tid])
check("self-test: a reader that skips rows is scored down and the misses are named", t["score"]["rows_found"] != "5 of 5" and any(x["missed"] for x in t["tables"]), t["score"])
fake([reader("liar")])
t = F.ai_test("USB", [tid])
check("self-test: invented facts are dropped by Python and counted", t["score"]["dropped_by_python"] >= 2 and t["score"]["rows_found"] == "5 of 5" and t["score"]["extra_on_table_pages"] == 0, t["score"])
llm_client.get_client = lambda feature: None
t = F.ai_test("USB", [tid])
check("self-test: with no AI it says so and scores nothing", t["ok"] is False and "AI" in t["note"] and t["calls"] <= 1)

# ---- components: a new component is a new entry
check("ordinal words are found in titles and names", C.ordinal_of("Secondary USB Controller Interrupts") == 1 and C.ordinal_of("USB3_PRI_DWC_USB3") == 0 and C.ordinal_of("Clocks") is None)

# ---- the chip a document is about, node-name consistency, controllers the documents mention without values
check("the chip name is guessed from the file name and first pages", F.guess_set("80-PF777-31_REV_D_SM8150_Linux_USB_Overview.pdf", ["SM8150 text SM8150"]) == "SM8150"
      and F.guess_set("notes.txt", ["nothing like a part number here"]) == "")
check("a document number such as PF777 is not taken for the chip", F.guess_set("80-PF777-31_REV_D_SM8150.pdf", [""]) == "SM8150")
check("ingest returns the guessed chip", F.ingest("SA6155P_notes.txt", NOMAP.encode(), "USB")["set"] == "SA6155P")
DIFF = "Memory map\n   0x0A600000   USB3_PRI_DWC_USB3   ssusb@a700000\n   0x0A800000   USB3_2ND_DWC_USB3   ssusb@a800000\n"
d1 = F.ingest("diff.txt", (DIFF + "\f" + NOMAP).encode(), "USB")
r = F.read("USB", [d1["doc_id"]], use_ai=False)
a0 = [i for i in r["items"] if i["id"] == "USB0.core_base"][0]
a1 = [i for i in r["items"] if i["id"] == "USB1.core_base"][0]
check("a node name that disagrees with the table address is flagged for review", a0["review"] and "node name" in a0["note"] and not a1["review"], a0)
ONLYMAP = "Memory map\n   0x0A600000   USB3_PRI_DWC_USB3   ssusb@a600000\n   0x0A800000   USB3_2ND_DWC_USB3   ssusb@a800000\n"
ONLYTAB = ONLYMAP + "\f Primary USB Controller Interrupts\n pwr_event_irq   130   power\n\nNote: The listed interrupt numbers do not include the offset (offset of 32).\n"
d2 = F.ingest("partial.txt", ONLYTAB.encode(), "USB")
r = F.read("USB", [d2["doc_id"]], use_ai=False)
check("a controller in the memory map without a table is reported as not covered", any("USB1 is listed in the memory map" in n and "nothing was read" in n for n in r["notes"]) and "[USB1]" not in r["spec"], r["notes"])

print("\nref_flow tests:", "FAILED " + str(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
