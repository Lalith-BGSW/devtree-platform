"""Cross-file checks: unreferenced pin states, undefined references, duplicate labels, new-state detection, workbook coverage.
Synthetic text only (no customer data), covering both pin-state styles and the syntax slips real vendor files contain."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import dts_check as dc

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok:
        FAILS.append(name)

class R:
    def __init__(self, **f): self.fields = f

PINS = '''
/* a { brace in a comment } and "a string with ; and { inside" */
&tlmm {
	uart_active: uart_active {            // nested mux/config style
		mux { pins = "gpio4", "gpio5"; function = "qup1"; };
		config { pins = "gpio4", "gpio5"; drive-strength = <2>; bias-disable; };
	};
	grouped {                              /* a wrapper that only groups states: not itself a state */
		g_sleep: g_sleep { mux { pins = "gpio7"; function = "gpio"; }; config { pins = "gpio7"; }; };
		g_active: g_active { mux { pins = "gpio7"; function = "qup2"; }; config { pins = "gpio7"; }; };
	};
	flat_state: flat_state { pins = "gpio_9"; function = "gpio"; bias-disable; };   /* flat (mainline) style */
	A: B: two_labels { mux { pins = "gpio11"; function = "gpio"; }; };
	orphan: orphan { mux { pins = "gpio12"; function = "gpio"; }; config { pins = "gpio12"; }; };
};
&slpi_tlmm {
	ssc_state: ssc_state { mux { pins = "gpio3"; function = "func1"; }; config { pins = "gpio3"; }; };
};
'''
USERS = '''
&uart { pinctrl-names = "default", "sleep"; pinctrl-0 = <&uart_active>; pinctrl-1 = <&g_sleep>; };
&other { pinctrl-0 = <&g_active &flat_state>; };
&third { pinctrl-0 = <&B &missing_state>; };
'''
r = dc.read(PINS)
labels = {s["label"] for s in r["states"]}
check("states found in both styles, groups skipped", labels == {"uart_active", "g_sleep", "g_active", "flat_state", "A", "B", "orphan", "ssc_state"}, labels)
check("two labels on one node both resolve", {"A", "B"} <= labels)
check("pins normalised (gpio_9 -> gpio9), duplicates in mux/config dropped", next(s for s in r["states"] if s["label"] == "flat_state")["pins"] == ["gpio9"]
      and next(s for s in r["states"] if s["label"] == "uart_active")["pins"] == ["gpio4", "gpio5"])
check("controller recorded per state", next(s for s in r["states"] if s["label"] == "ssc_state")["controller"] == "slpi_tlmm"
      and next(s for s in r["states"] if s["label"] == "uart_active")["controller"] == "tlmm")
rr = dc.read(USERS)
check("pinctrl-N references found, other properties ignored", {x["label"] for x in rr["refs"]} == {"uart_active", "g_sleep", "g_active", "flat_state", "B", "missing_state"})

a = dc.analyze({"pins.dtsi": PINS, "users.dts": USERS})
check("unreferenced = defined in your files and used nowhere", {s["label"] for s in a["unreferenced"]} == {"A", "orphan", "ssc_state"}, a["unreferenced"])
check("undefined = referenced but defined nowhere", [u["label"] for u in a["undefined"]] == ["missing_state"], a["undefined"])
check("no duplicates in clean text", a["duplicates"] == [])

b = dc.analyze({"pins.dtsi": PINS}, {"bsp.dtsi": USERS})
check("a state used only by a reference (BSP) file is not unreferenced", "uart_active" not in {s["label"] for s in b["unreferenced"]})
check("reference files are never listed as unreferenced themselves", all(s["file"] == "pins.dtsi" for s in b["unreferenced"]))

dup = dc.analyze({"mine.dtsi": '&tlmm { uart_active: uart_active { mux { pins = "gpio1"; }; }; };'}, {"bsp.dtsi": PINS})
check("a label defined in your file and in the BSP is a duplicate", [d["label"] for d in dup["duplicates"]] == ["uart_active"]
      and {w["side"] for w in dup["duplicates"][0]["where"]} == {"own", "reference"}, dup["duplicates"])

SLIP = '&tlmm {\n a: a { mux { pins = "gpio1"; }; };\n };\n};\n b: b { mux { pins = "gpio2"; }; };\n'   # a stray closing brace
s = dc.read(SLIP)
check("a stray '}' does not hide the states after it", {x["label"] for x in s["states"]} >= {"a"}, s)
OPEN = '&tlmm { a: a { mux { pins = "gpio1"; };\n'                                                              # never closed
check("an unclosed node still yields what was read", {x["label"] for x in dc.read(OPEN)["states"]} == {"a"})

before = '&tlmm { old: old { mux { pins = "gpio1"; }; }; };'
after = before + '\n&tlmm { new_used: new_used { mux { pins = "gpio2"; }; }; new_free: new_free { mux { pins = "gpio3"; }; }; };\n&usb0 { pinctrl-0 = <&new_used>; };'
nu = dc.unreferenced_new_states(before, after)
check("only NEW states with no reference are reported (old ones are not this run's)", [x["label"] for x in nu] == ["new_free"], nu)
cm = dc.unreferenced_comment(nu, {"gpio3": "HUB_RST"})
check("the comment names the label, the pin and its signal, and says what to do", "new_free: gpio3 (HUB_RST)" in cm and "NEEDS REVIEW" in cm, cm)
check("the comment is itself valid dts text (comments only)", dc.read(after + "\n" + cm)["states"] == dc.read(after)["states"])

recs = [R(ball_name="GPIO_4", gen5_signal_name="X:SIG", selected_interface="UART"),
        R(ball_name="GPIO_5", gen5_signal_name="X:SIG2", selected_interface="UART"),
        R(ball_name="GPIO_6", gen5_signal_name="X:NO_STATE", selected_interface="I2C"),
        R(ball_name="GPIO_8", gen5_signal_name="", selected_interface=""),
        R(ball_name="SSC_2", gen5_signal_name="X:SSC", selected_interface="I2C"),
        R(ball_name="VDD_1", gen5_signal_name="", selected_interface=""),
        R(ball_name="GPIO_4", gen5_signal_name="X:SIG", selected_interface="UART")]
cv = dc.coverage(recs, dc.claimed_pins({"p": PINS}))
check("coverage: claimed / gap / unused / other controller", cv["claimed"] == 2 and [g["pin"] for g in cv["gap"]] == ["gpio6"]
      and [u["pin"] for u in cv["unused"]] == ["gpio8"] and cv["other_controller"] == 1, cv)
check("a pin listed twice in the workbook counts once", cv["claimed"] == 2)
cv2 = dc.coverage(recs, dc.claimed_pins({"p": PINS}, {"bsp": USERS + '&tlmm { bsp_state: bsp_state { mux { pins = "gpio6"; }; }; };'}))
check("a BSP state counts as claiming its pin only when something references it", cv2["gap"] and cv2["gap"][0]["pin"] == "gpio6")
cv3 = dc.coverage(recs, dc.claimed_pins({"p": PINS}, {"bsp": '&x { pinctrl-0 = <&bsp_state>; };\n&tlmm { bsp_state: bsp_state { mux { pins = "gpio6"; }; }; };'}))
check("...and does once it is referenced", cv3["gap"] == [] and cv3["claimed"] == 3, cv3)
check("custom column readers work", dc.coverage([R(pin="GPIO_1", sig="S")], set(), ball_of=lambda r: r.fields["pin"], signal_of=lambda r: r.fields["sig"])["gap"][0]["signal"] == "S")

md = dc.markdown(a, cv)
check("report has the sections", all(t in md for t in ("Defined but not referenced", "Referenced but not defined", "defined more than once", "With a signal but no pin state")))
check("report says so when no reference files were given", "no BSP / board files" in md)
print("FAILED: " + ", ".join(FAILS) if FAILS else "all dts_check tests passed")
sys.exit(1 if FAILS else 0)
