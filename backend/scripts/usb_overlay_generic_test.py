"""USB on a SoC without TLMM numbers: the Qualcomm 'controller' layout (&usbN + pinctrl-0) is written for pins whose names carry a USB instance and role.
Nothing project-specific; what the workbook cannot state is NEEDS REVIEW; every pinctrl-0 reference exists in the pinmux file."""
import os, sys, re
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..")); sys.path.insert(0, os.path.join(here, "..", "tool"))
from app import generic_fallback as gf
FAILS = []
def check(n, ok, info=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(n)
P = lambda pin, sig, label: {"pin": pin, "signal": sig, "function": "gpio", "label": label}
pins = [P("P1", "CPU_USB30_CTRL_1V8:USB_OC_B", "usb30_oc_b"), P("P2", "CPU_USB30_CTRL_1V8:USB_PWR_EN", "usb30_pwr_en"),
        P("P3", "CPU_USB20_0_CTRL_3V3:VBUS_PWR_EN_B", "usb20_0_vbus_b"), P("P4", "CPU_USB20_0_CTRL_3V3:VBUS_PWR_EN_B", "usb20_0_vbus_b_p4"),
        P("P5", "CPU_USBHUB_CTRL_1V8:HUB_RST", "hub_rst"), P("P6", "CPU_FOO:BAR", "foo_bar")]
text, labels = gf.usb_consumers(pins)
check("one block per USB instance, numbered from the names", labels == ["usb0", "usb1"], labels)
check("pinctrl-0 lists the oc and vbus states of the instance", "pinctrl-0 = <&usb30_oc_b &usb30_pwr_en>;" in text and "pinctrl-0 = <&usb20_0_vbus_b>;" in text, text)
check("an alternate pin on the same net is not referenced twice", "alternate pin on the same net: P4" in text and "usb20_0_vbus_b_p4>" not in text.split("pinctrl-0")[2] if text.count("pinctrl-0") > 2 else "usb20_0_vbus_b_p4>" not in text)
check("polarity comes from the name suffix (_B = active low)", "vbus-out-gpio = <&gpio_controller PIN_INDEX GPIO_ACTIVE_LOW>; for P3" in text and "oc-gpio = <&gpio_controller PIN_INDEX GPIO_ACTIVE_LOW>; for P1" in text and "GPIO_ACTIVE_HIGH>; for P2" in text)
check("gpio numbers, debounce, mode and dwc3 are NEEDS REVIEW, never invented", text.count("NEEDS REVIEW") >= 7 and "tlmm" not in text and "debounce-delay-ms =" not in text and "qcom," not in text)
check("pins with no instance/role are listed, not wired", "P5 (hub_rst)" in text and "P6 (foo_bar)" in text)
check("no pin with a USB instance -> no overlay", gf.usb_consumers([P("P6", "CPU_FOO:BAR", "x")]) == ("", []))
# verify: a reference to a state missing from the pinmux file is wrong
files = [{"role": "pinmux", "text": "&pinctrl {\n\tusb30_oc_b: usb30_oc_b {\n\t};\n};\n"}, {"role": "overlay", "text": "&usb0 {\n\tpinctrl-0 = <&usb30_oc_b &gone>;\n};\n"}]
r = gf.verify_gpio(files, [], lambda r: (None, None))
check("verify flags a pinctrl-0 reference that has no state", any("&gone" in w for w in r["wrong"]), r)

X = os.environ.get("PINMUX_T3_XLSX") or "/mnt/user-data/attachments/5345743e-5162-5c76-a3c8-876da9f37e69/6edbb5d7-Suzuki_DAX_TCC8050_Dolphin3_PinMux_2.xlsm"
PROJ = os.environ.get("PINMUX_T3_PROJECT") or "A0_sample"
if os.path.exists(X):
    import ai_review_tool as rt
    fs = rt.run_kind(X, PROJ, "usb")
    ov = next((t for n, t in fs.items() if n.endswith("_overlay.dts")), "")
    pm = next((t for n, t in fs.items() if n.endswith("_pinmux.dtsi")), "")
    check("a workbook without TLMM numbers now gets a USB overlay", "&usb" in ov, list(fs))
    states = set(re.findall(r"\n\t(\w+): [\w-]+ \{", "\n" + pm))
    refs = [r for g in re.findall(r"pinctrl-0 = <([^>]*)>", ov) for r in re.findall(r"&(\w+)", g)]
    check("every reference in the overlay is a state of the pinmux file", refs and all(r in states for r in refs), refs)
    body = re.sub(r"\A/\*.*?\*/", "", ov, count=1, flags=re.S)
    check("the overlay names no project", PROJ.lower() not in body.lower())
print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"); sys.exit(1 if FAILS else 0)
