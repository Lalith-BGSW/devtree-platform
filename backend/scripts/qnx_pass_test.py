"""QNX pass-through generator: parsing, checks, both output styles. Synthetic numbers only."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import qnx_pass as q

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(name)

GOOD = """
# example
[U0]
core_base = 0x1000000, 0x100000      # comment
phy_base  = 0x2000000, 0x180, host=0x2100000, perms=r
irq_a = 300
irq_b = 0x12d
[U1]
core_base = 0x3000000, 0x100000
irq_a = 400
"""
r = q.run(GOOD)
check("good input is ok", r["ok"] and not [p for p in r["problems"] if p["level"] == "error"], r["problems"])
check("counts", r["summary"] == {"controllers": 2, "regions": 3, "interrupts": 3}, r["summary"])
check("text: region line", "pass loc mem:0x01000000,0x100000,rw=0x01000000 #U0 core_base" in r["text"])
check("text: read-only region uses r= and the host override", "pass loc mem:0x02000000,0x180,r=0x02100000 #U0 phy_base" in r["text"])
check("text: interrupts incl. hex input", "pass intr gic:300=300 #U0 irq_a" in r["text"] and "pass intr gic:301=301 #U0 irq_b" in r["text"])
check("text: sections per controller", "#U0\n" in r["text"] and "#U0 Interrupts" in r["text"] and "#U1\n" in r["text"])
check("dtsi: loc node", 'passthrough@0x1000000{' in r["dtsi_loc"] and "guest_addr = <0x1000000>;" in r["dtsi_loc"] and 'perms = "rwn";' in r["dtsi_loc"])
check("dtsi: host and perms honoured", "host_addr = <0x2100000>;" in r["dtsi_loc"] and 'perms = "r";' in r["dtsi_loc"])
check("dtsi: intr node", "passthrough-intr@300{" in r["dtsi_intr"] and "intr = <300 300 >;" in r["dtsi_intr"])
check("dtsi braces balance", r["dtsi_loc"].count("{") == r["dtsi_loc"].count("}") and r["dtsi_intr"].count("{") == r["dtsi_intr"].count("}"))

def errs(spec): return [p["message"] for p in q.run(spec)["problems"] if p["level"] == "error"]
def warns(spec): return [p["message"] for p in q.run(spec)["problems"] if p["level"] == "warning"]
check("overlap is an error and nothing is written", errs("[A]\na = 0x1000, 0x1000\nb = 0x1800, 0x100\n") and not q.run("[A]\na = 0x1000, 0x1000\nb = 0x1800, 0x100\n")["text"])
check("touching regions are fine", not errs("[A]\na = 0x1000, 0x1000\nb = 0x2000, 0x100\ni = 1\n"))
check("bad number", any("not a number" in e for e in errs("[A]\ni = zz\n")))
check("zero size", any("above zero" in e for e in errs("[A]\na = 0x1000, 0\ni = 1\n")))
check("interrupt out of GIC range", any("GIC range" in e for e in errs("[A]\ni = 1020\n")))
check("duplicate interrupt is a warning, output still written", warns("[A]\ni = 5\nj = 5\n") and q.run("[A]\ni = 5\nj = 5\n")["ok"])
check("value before a heading", any("heading" in e for e in errs("i = 5\n")))
check("bad perms", any("perms" in e for e in errs("[A]\na = 0x1000, 0x10, perms=zz\n")))
check("line without '='", any("expected" in e for e in errs("[A]\njunk\n")))
check("empty controller warns", any("nothing is passed" in w for w in warns("[A]\n[B]\ni = 3\n")))
check("missing regions / interrupts warn", any("no memory regions" in w for w in warns("[A]\ni = 3\n")) and any("no interrupts" in w for w in warns("[A]\na = 0x1000, 0x10\n")))
check("nothing given is not ok", not q.run("# only a comment\n")["ok"])

# ---- full gvm file and extraction from a Linux USB dtsi (synthetic node names/numbers) ----
g = q.run(GOOD, "demo")["gvm"]
check("gvm: same nesting as the vendor file", all(x in g for x in ("qcom_gvms {", "qcom_gvm1 {", "gvm-demo_dt {", "guest-passthroughs{", "type-loc{", "type-intr{")))
check("gvm: braces balance", g.count("{") == g.count("}"))
check("gvm: nodes in the right sections", g.index("type-loc{") < g.index("passthrough@0x1000000{") < g.index("type-intr{") < g.index("passthrough-intr@300{"))
check("gvm: guest name is cleaned", "gvm-a_b_dt" in q.run(GOOD, "a b")["gvm"])

LIN = """
&soc {
	/* first */
	ua: ssusb@1000000 {
		compatible = "x";
		reg = <0x01000000 0x100000>;
		reg-names = "core_base";
		interrupts-extended = <&pdc 9 IRQ_TYPE_EDGE_RISING>, <&intc GIC_SPI 130 IRQ_TYPE_LEVEL_HIGH>, <&pdc 8 IRQ_TYPE_EDGE_RISING>;
		interrupt-names = "dp_hs_phy_irq", "pwr_event_irq", "dm_hs_phy_irq";
		dwc3@1000000 {
			reg = <0x01000000 0xcd00>;
			interrupts = <GIC_SPI 133 IRQ_TYPE_LEVEL_HIGH>;
			usb-phy = <&pa>, <&nop>;
		};
	};
	pa: hsphy@2000000 {
		reg = <0x2000000 0x110>, <0x00780000 0x4>;
		reg-names = "hsusb_phy_base", "phy_rcal_reg";
	};
	nop: nop { compatible = "usb-nop-xceiv"; };
	ub: ssusb@3000000 {
		reg = <0x03000000 0x100000>;
		reg-names = "core_base";
		interrupts-extended = <&intc GIC_SPI 200 IRQ_TYPE_LEVEL_HIGH>;
		interrupt-names = "pwr_event_irq";
		dwc3@3000000 { interrupts = <GIC_SPI 203 IRQ_TYPE_LEVEL_HIGH>; usb-phy = <&pb>; };
	};
	pb: hsphy@4000000 { reg = <0x4000000 0x110>; reg-names = "hsusb_phy_base"; };
	other: i2c@5000000 { reg = <0x5000000 0x100>; reg-names = "core_base_not"; };
};
"""
spec, notes = q.extract_linux_usb(LIN)
check("extract: both controllers, named from their labels", "[UA]" in spec and "[UB]" in spec and "i2c" not in spec.lower(), spec)
check("extract: core and PHY base with sizes", "core_base = 0x1000000, 0x100000" in spec and "hsusb_phy_base = 0x2000000, 0x110" in spec)
check("extract: SPI interrupts get +32, controller and dwc3", "pwr_event_irq = 162" in spec and "dwc3 = 165" in spec and "pwr_event_irq = 232" in spec and "dwc3 = 235" in spec)
check("extract: PDC interrupts are kept as 'pdc N', not guessed", "dp_hs_phy_irq = pdc 9" in spec and "dm_hs_phy_irq = pdc 8" in spec, spec)
check("extract: tells you to add interrupts the file does not list", any("ss_phy_irq" in n for n in notes), notes)
nooff = q.run(spec)
check("generate: PDC interrupts without an offset are an error and nothing is written", not nooff["ok"] and any("PDC offset" in p["message"] for p in nooff["problems"]) and not nooff["text"])
withoff = q.run(spec + "[UA2]\nss_phy_irq = pdc 6\n" if False else spec, "g", 512)
check("generate: with the offset PDC interrupts become GIC numbers", withoff["ok"] and "gic:521=521 #UA dp_hs_phy_irq" in withoff["text"] and "gic:520=520 #UA dm_hs_phy_irq" in withoff["text"], withoff["problems"])
check("generate: all of a controller's interrupts appear, in the order given", [l.split("#")[1] for l in withoff["text"].splitlines() if l.startswith("pass intr") and "#UA " in l] == ["UA dp_hs_phy_irq", "UA pwr_event_irq", "UA dm_hs_phy_irq", "UA dwc3"])
hand = q.run("[U]\ncore_base = 0x1000, 0x100\nss_phy_irq = pdc 6\nd = 521\n", "g", 512)
check("a hand-added ss_phy_irq = pdc 6 resolves with the offset", "gic:518=518 #U ss_phy_irq" in hand["text"] and hand["ok"], hand["problems"])
check("extract: other PHY registers are noted, not added", any("phy_rcal_reg" in n for n in notes) and "phy_rcal_reg" not in spec)
spec2, _ = q.extract_linux_usb(LIN, 512)
check("extract: with an offset PDC interrupts are converted", "dp_hs_phy_irq = 521" in spec2 and "dm_hs_phy_irq = 520" in spec2)
check("extract: result goes straight into the generator", q.run(spec2)["ok"])
check("extract: a missing ss_phy_irq is pointed out, not invented", any("ss_phy_irq" in n for n in notes) and "ss_phy" not in spec)
check("extract: nothing found is said", q.extract_linux_usb("&soc { };")[1])
print("FAILED: " + ", ".join(FAILS) if FAILS else "all qnx_pass tests passed")
sys.exit(1 if FAILS else 0)
