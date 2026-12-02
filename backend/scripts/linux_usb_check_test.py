"""Base-file include navigation + Linux USB check, on small synthetic files (nothing project specific)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import linux_usb_check as L

USB = '''&soc {
	usb0: ssusb@a600000 {
		reg = <0x0a600000 0x100000>;
		reg-names = "core_base";
		interrupts-extended = <&pdc 9 IRQ_TYPE_EDGE_RISING>,
				<&intc GIC_SPI 130 IRQ_TYPE_LEVEL_HIGH>;
		interrupt-names = "dp_hs_phy_irq", "pwr_event_irq";
		dwc3@a600000 {
			interrupts = <GIC_SPI 133 IRQ_TYPE_LEVEL_HIGH>;
			usb-phy = <&phy0>, <&nop>;
		};
	};
	phy0: hsphy@88e2000 {
		reg = <0x88e2000 0x110>, <0x007801f8 0x4>;
		reg-names = "hsusb_phy_base", "phy_rcal_reg";
	};
};
'''
FILES = {
    "top/base.dts": '#include "mid.dtsi"\n#include <dt-bindings/x.h>\n// #include "commented.dtsi"\n',
    "top/mid.dtsi": '#include "gone.dtsi"\n#include "../lib/usb.dtsi"\n#include "base.dts"\n',   # cycle back to base
    "lib/usb.dtsi": USB,
    "other/unrelated.dtsi": USB.replace("a600000", "b600000"),
}
g = L.graph(FILES, "top/base.dts")
assert g["order"] == ["top/base.dts", "top/mid.dtsi", "lib/usb.dtsi"], g["order"]
assert g["missing"] == [{"file": "top/mid.dtsi", "include": "gone.dtsi"}], g["missing"]
assert g["headers"] == ["dt-bindings/x.h"]

SPEC = "[USB0]\ncore_base = 0xa600000, 0x100000\nhsusb_phy_base = 0x88e2000, 0x110\ndp_hs_phy_irq = pdc 9\npwr_event_irq = 162\ndwc3 = 165\n"
r = L.run(FILES, "top/base.dts", SPEC, 512)
assert r["ok"] and r["summary"]["ok"] == 5 and r["summary"]["wrong"] == 0 and r["verify"]["ok"], r["summary"]
assert not any(f["changed"] for f in r["files"]) and len(r["missing_includes"]) == 1
assert "other/unrelated.dtsi" not in r["reached"]

bad = SPEC.replace("0x100000", "0x200000").replace("pwr_event_irq = 162", "pwr_event_irq = 170") + "ss_phy_irq = pdc 6\n"
r = L.run(FILES, "top/base.dts", bad, 512)
assert r["summary"]["wrong"] == 2 and r["summary"]["missing"] == 1 and r["verify"]["ok"], r["summary"]
t = next(f["text"] for f in r["files"] if f["changed"])
assert "0x0a600000 0x200000" in t and "GIC_SPI 138" in t and '"ss_phy_irq"' in t and "<&pdc 6 IRQ_TYPE_EDGE_RISING>" in t
assert FILES["lib/usb.dtsi"].count("\n") + 2 == t.count("\n")          # exactly two lines added, nothing else moved
assert r["files"][0]["path"] in r["reached"]
# original input untouched
assert "0x100000" in FILES["lib/usb.dtsi"]

# unknown controller and bad data
r = L.run(FILES, "top/base.dts", "[USB7]\ncore_base = 0x1000, 0x10\n", 512)
assert r["summary"]["missing"] == 1 and "not added" in r["items"][0]["detail"]
# no offset: "pdc N" values are compared pin to pin; a GIC number against a PDC pin needs the offset
r = L.run(FILES, "top/base.dts", "[USB0]\ndp_hs_phy_irq = pdc 9\npwr_event_irq = 162\n", None)
assert r["ok"] and r["summary"]["ok"] == 2, r["summary"]
r = L.run(FILES, "top/base.dts", "[USB0]\ndp_hs_phy_irq = pdc 12\nss_phy_irq = pdc 6\n", None)
assert r["summary"]["wrong"] == 1 and r["summary"]["missing"] == 1 and r["verify"]["ok"], r["summary"]
assert "<&pdc 12 " in next(f["text"] for f in r["files"] if f["changed"])
r = L.run(FILES, "top/base.dts", "[USB0]\ndp_hs_phy_irq = 521\n", None)
assert r["summary"]["decision"] == 1 and "PDC offset" in r["items"][0]["detail"]
assert not L.run(FILES, "nope.dts", SPEC, 512)["ok"]
print("all linux_usb_check tests passed")

# ---- placement (ask mode): nothing is added until the user chooses where
ASK = SPEC + "ss_phy_irq = pdc 6\n"
r = L.run(FILES, "top/base.dts", ASK, 512, placement={})
it = next(i for i in r["items"] if i["label"].endswith("ss_phy_irq"))
assert it["status"] == "missing" and it["place"]["suggested"] == "lib/usb.dtsi" and it["place"]["can_new"], it
assert not any(f["changed"] for f in r["files"]) and not r["verify"]["ok"]
# 1) into the controller's own file
r = L.run(FILES, "top/base.dts", ASK, 512, placement={"USB0.ss_phy_irq": "lib/usb.dtsi"})
assert r["verify"]["ok"] and "<&pdc 6 " in next(f["text"] for f in r["files"] if f["changed"])
# 2) a new file, included from the base, holding an override block
r = L.run(FILES, "top/base.dts", ASK, 512, placement={"USB0.ss_phy_irq": "NEW:usb_extra.dtsi"})
assert r["verify"]["ok"], r["verify"]
ch = {f["path"]: f["text"] for f in r["files"] if f["changed"]}
assert "top/usb_extra.dtsi" in ch and "&usb0 {" in ch["top/usb_extra.dtsi"] and '"ss_phy_irq"' in ch["top/usb_extra.dtsi"]
assert '#include "usb_extra.dtsi"' in ch["top/base.dts"] and "lib/usb.dtsi" not in ch
assert "top/usb_extra.dtsi" in r["reached"]
# the check run again on the corrected files is all OK (the override is read, not ignored)
again = L.run({**FILES, **ch}, "top/base.dts", ASK, 512, placement={})
assert again["summary"]["ok"] == 6 and again["verify"]["ok"], again["summary"]
# 3) a file that is not read after the controller's file could be ignored: refused, nothing written
r = L.run(FILES, "top/base.dts", ASK, 512, placement={"USB0.ss_phy_irq": "other/unrelated.dtsi"})
assert "not read after" in next(i for i in r["items"] if i["label"].endswith("ss_phy_irq"))["detail"] and not any(f["changed"] for f in r["files"])
# aliases: the data says USB9, the files call it usb0
r = L.run(FILES, "top/base.dts", SPEC.replace("USB0", "USB9"), 512, aliases={"USB9": "USB0"})
assert r["summary"]["ok"] == 5, r["summary"]
print("placement and alias tests passed")

# an override block must carry the in-place fixes of the same run (else it would undo them)
bad2 = SPEC.replace("pwr_event_irq = 162", "pwr_event_irq = 170") + "ss_phy_irq = pdc 6\n"
r = L.run(FILES, "top/base.dts", bad2, 512, placement={"USB0.ss_phy_irq": "NEW:usb_extra.dtsi"})
assert r["verify"]["ok"], r["verify"]
ch = {f["path"]: f["text"] for f in r["files"] if f["changed"]}
assert "GIC_SPI 138" in ch["lib/usb.dtsi"] and "GIC_SPI 138" in ch["top/usb_extra.dtsi"], "the override block lost the fix"
again = L.run({**FILES, **ch}, "top/base.dts", bad2, 512, placement={})
assert again["summary"]["ok"] == 6 and again["verify"]["ok"], again["summary"]
print("override + in-place fix test passed")

# the whole USB controller is in no linked file: one question (which file), then it is built from the user's values and verified
MF = {"top/base.dts": '#include "soc.dtsi"\n#include "plat-usb.dtsi"\n', "top/soc.dtsi": '/ { soc: soc { ranges; }; };\n', "top/plat-usb.dtsi": "// nothing here yet\n"}
asked = L.run(MF, "top/base.dts", SPEC, 512, placement={})
ctl = asked["items"][0]
assert ctl["id"] == "USB0.controller" and ctl["place"]["suggested"] == "top/plat-usb.dtsi" and "choose where" in ctl["detail"], ctl
assert not any(f["changed"] for f in asked["files"]), "nothing may be written before the user chooses"
for choice in ("top/plat-usb.dtsi", "NEW:usb_added.dtsi", "top/base.dts"):
    r = L.run(MF, "top/base.dts", SPEC, 512, placement={"USB0.controller": choice})
    assert r["verify"]["ok"], (choice, r["verify"])
    nf = {f["path"]: f["text"] for f in r["files"] if f["changed"]}
    again = L.run({**MF, **nf}, "top/base.dts", SPEC, 512, placement={})
    assert again["summary"]["ok"] == 5 and again["summary"]["missing"] == 0, (choice, again["summary"])
    assert "interrupts = <GIC_SPI 133" in "".join(nf.values()), "the dwc3 child must use the plain interrupt form"
print("missing controller placement test passed")
