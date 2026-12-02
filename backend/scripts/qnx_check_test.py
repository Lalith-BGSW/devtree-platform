"""QNX base DTS check: merge by node path across files, compare, fix on copies, verify. Synthetic files, no vendor data."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import qnx_check as qc

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(name)

def node(addr, size, comment, host=None, perms="rwn"):
    return (f'\t\t\t\t\t\t\tpassthrough@0x{addr:x}{{\n\t\t\t\t\t\t\t\tcmd = "pass";\n\t\t\t\t\t\t\t\ttype = "loc";\n\t\t\t\t\t\t\t\tguest_addr = <0x{addr:x}>;\n'
            f'\t\t\t\t\t\t\t\tsize = <0x{size:x}>;\n\t\t\t\t\t\t\t\tperms = "{perms}";\n\t\t\t\t\t\t\t\thost_addr = <0x{host or addr:x}>;\n\t\t\t\t\t\t\t\tinline_comment = "{comment}";\n\t\t\t\t\t\t\t}};\n')
def inode(n, comment):
    return f'\t\t\t\t\t\t\tpassthrough-intr@{n}{{\n\t\t\t\t\t\t\t\tcmd = "pass";\n\t\t\t\t\t\t\t\ttype = "intr";\n\t\t\t\t\t\t\t\tintr = <{n} {n} >;\n\t\t\t\t\t\t\t\tinline_comment = "{comment}";\n\t\t\t\t\t\t\t}};\n'
def wrap(loc="", intr="", extra=""):
    return ('/* header { not a node } */\n/ {\n    qcom_gvms {\n\t\tqcom_gvm1 {\n\t\t\tgvm-demo_dt {\n\t\t\t\tguest-passthroughs{\n'
            f'\t\t\t\t\ttype-loc{{\n{loc}\t\t\t\t\t}};\n\t\t\t\t\ttype-intr{{\n{intr}\t\t\t\t\t}};\n{extra}\t\t\t\t}};\n\t\t\t}};\n\t\t}};\n    }};\n}};\n')

# two files that merge by node path: loc in one, interrupts in the other
F1 = wrap(loc=node(0x1000000, 0x100000, "U0 core_base") + node(0x2000000, 0x1000, "U0 hsusb_phy_base"))
F2 = wrap(intr=inode(300, "U0 irq_a") + inode(301, "U0 irq_b"))
FILES = {"a/loc.dtsi": F1, "b/intr.dtsi": F2}

v = qc.collect(FILES)
check("both files merge: entries from each are found", len(v["loc"]) == 2 and len(v["intr"]) == 2, (len(v["loc"]), len(v["intr"])))
check("each entry remembers its file", {e["file"] for e in v["loc"]} == {"a/loc.dtsi"} and {e["file"] for e in v["intr"]} == {"b/intr.dtsi"})

SPEC_OK = "[U0]\ncore_base = 0x1000000, 0x100000\nhsusb_phy_base = 0x2000000, 0x1000\nirq_a = 300\nirq_b = 301\n"
r = qc.run(FILES, SPEC_OK)
check("everything matching: all ok, nothing changed", r["ok"] and r["summary"]["ok"] == 4 and not any(f["changed"] for f in r["files"]), r.get("summary"))

SPEC_FIX = "[U0]\ncore_base = 0x1000000, 0x100000\nhsusb_phy_base = 0x2000000, 0x180\nirq_a = 300\nirq_c = 302\n[U1]\nbase = 0x3000000, 0x2000\n"
r = qc.run(FILES, SPEC_FIX)
changed = {f["path"]: f["text"] for f in r["files"] if f["changed"]}
check("wrong size is fixed in the file that owns it", "size = <0x180>;" in changed["a/loc.dtsi"] and "a/loc.dtsi" in changed)
check("missing interrupt is added to the file that holds type-intr", "passthrough-intr@302{" in changed["b/intr.dtsi"])
check("missing region is added to the file that holds type-loc", "passthrough@0x3000000{" in changed["a/loc.dtsi"])
check("only the files that needed changes are returned as changed", set(changed) == {"a/loc.dtsi", "b/intr.dtsi"}, set(changed))
check("the original text is never modified", FILES["a/loc.dtsi"] == F1 and FILES["b/intr.dtsi"] == F2)
check("verification re-reads the result and passes", r["verify"]["ok"] and not r["verify"]["pending"], r["verify"])
check("a small number of lines changed, no more", r["verify"]["lines_changed"]["a/loc.dtsi"] <= 12 and r["verify"]["lines_changed"]["b/intr.dtsi"] <= 8, r["verify"]["lines_changed"])
v2 = qc.collect({p: changed.get(p, FILES[p]) for p in FILES})
check("the fixed files parse cleanly and keep the untouched entries", not v2["problems"] and any(e["addr"] == 0x1000000 for e in v2["loc"]) and len(v2["loc"]) == 3)
check("inserted nodes use the neighbours' indentation", "\t\t\t\t\t\t\tpassthrough-intr@302{" in changed["b/intr.dtsi"])
check("a report and a zip with only the changed files come back", "| U0 hsusb_phy_base |" in r["report_text"] and r["zip_b64"])

# a base entry at a different address with the controller's name: asked, not edited
BASE = wrap(loc=node(0x1100000, 0x100000, "U0 core_base"))
r = qc.run({"x.dtsi": BASE}, "[U0]\ncore_base = 0x1000000, 0x100000\n")
it = r["items"][0]
check("same name at another address is a decision, nothing edited", it["status"] == "decision" and not any(f["changed"] for f in r["files"]) and r["verify"]["decisions"] == ["U0 core_base"], r["items"])
r2 = qc.run({"x.dtsi": BASE}, "[U0]\ncore_base = 0x1000000, 0x100000\n", accept=[it["id"]])
t2 = [f["text"] for f in r2["files"] if f["changed"]][0]
check("accepting the decision replaces the old entry, no duplicate", "0x1000000" in t2 and "0x1100000" not in t2 and r2["verify"]["ok"], r2["verify"])

# nothing to add to: a new file is made
r = qc.run({"y.dtsi": "/ { other { x = <1>; }; };\n"}, "[U0]\ncore_base = 0x1000, 0x10\nirq = 5\n", guest="g")
newf = [f for f in r["files"] if f["path"] == "qnx_usb_passthrough_added.dtsi"]
check("no pass-through section anywhere: a new file holds the additions", newf and newf[0]["changed"] and "passthrough@0x1000{" in newf[0]["text"] and "passthrough-intr@5{" in newf[0]["text"], r["files"])
check("the new file is verified too", r["verify"]["ok"], r["verify"])

# tolerance and safety
check("a stray brace and an unclosed node are reported, not fatal", qc.collect({"z": "/ { a { }; };\n};\n/ { b {\n"})["problems"])
check("missing include is listed", qc.collect({"m.dtsi": '#include "nothere.dtsi"\n/ { };'})["missing_includes"] == [("m.dtsi", "nothere.dtsi")])
check("include of an uploaded file (any folder) is found", not qc.collect({"d/m.dtsi": '#include "x.dtsi"\n', "e/x.dtsi": "/ { };"})["missing_includes"])
check("strings with ';', '{' and '//' do not break parsing", len(qc.collect({"s": wrap(loc=node(1, 1, "a; b { c // d"))})["loc"]) == 1)
check("upload paths are made safe", qc.safe_path("../../etc/x.dtsi") == "etc/x.dtsi" and qc.safe_path("C:\\a\\b.dts") == "a/b.dts" and qc.safe_path("") == "file0.dtsi")
check("bad data stops before any check", not qc.run(FILES, "[U0]\nx = 0x10, 0\n")["ok"])
check("a PDC value with no offset stops before any check", not qc.run(FILES, "[U0]\nx = pdc 9\n")["ok"] and qc.run(FILES, "[U0]\nx = pdc 9\n", 512)["ok"])
# ---- placement (ask mode) for gvm files
SPEC_P = "[USB0]\ncore_base = 0xa600000, 0x100000\nnewirq = 999\n"
r = qc.run(FILES, SPEC_P, None, None, "guest", placement={})
miss = [i for i in r["items"] if i["status"] == "missing"]
assert miss and all("place" in i for i in miss), r["items"]
assert not any(f["changed"] for f in r["files"]) and not r["verify"]["ok"]
sug = miss[0]["place"]["suggested"]
assert sug in FILES and sug in miss[0]["place"]["files"]
# the user picks the suggested file
r = qc.run(FILES, SPEC_P, None, None, "guest", placement={miss[0]["id"]: sug})
assert r["verify"]["ok"] and any(f["changed"] and f["path"] == sug for f in r["files"]), r["verify"]
assert next(i for i in r["items"] if i["id"] == miss[0]["id"])["detail"].startswith("added to "), r["items"]
# the user picks a new file: created beside the base, included from the base file
r = qc.run({**FILES, "a/base.dts": '#include "loc.dtsi"\n#include "../b/intr.dtsi"\n'}, SPEC_P, None, None, "guest",
           placement={miss[0]["id"]: "NEW:extra.dtsi"}, base="a/base.dts")
ch = {f["path"]: f["text"] for f in r["files"] if f["changed"]}
assert "a/extra.dtsi" in ch and '#include "extra.dtsi"' in ch["a/base.dts"], list(ch)
assert "passthrough-intr@999" in ch["a/extra.dtsi"] and r["verify"]["ok"], r["verify"]
print("gvm placement tests passed")

print("FAILED: " + ", ".join(FAILS) if FAILS else "all qnx_check tests passed")
sys.exit(1 if FAILS else 0)
