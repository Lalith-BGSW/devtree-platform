"""Non-TLMM fallback inside the SPI/UART/I2C/Combined tools: triggered by the data (no TLMM number), never by project name."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import generic_fallback as gf, combined_dts

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok:
        FAILS.append(name)

class R:
    def __init__(self, **f): self.fields = f

def row(ball, inst, pm, mux, sig):
    return R(ball_name=ball, selected_interface=inst, pinmuxed_name=pm, pinmux_setting=mux, gen5_signal_name=sig,
             pull_enable="0: disable", pull_select="", drive_strength="1: x4", ball_id="X1")

recs = [row("GPIO_A06", "GPSB_06", "GSCK06", 6, "S:SPI_CLK"), row("GPIO_A07", "GPSB_06", "GSCMD06", 6, "S:SPI_CS_B"),
        row("GPIO_A04", "I2C_03", "I2C_SCL03", 8, "V:I2C_SCL"), row("GPIO_A05", "I2C_03", "I2C_SDA03", 8, "V:I2C_SDA")]
no_tlmm = lambda r: (None, None)
g = gf.build(recs, "T", "spi", no_tlmm, "spi")
check("builds for pins without a TLMM number", g and len(g["pins"]) == 2 and g["soc_known"] is False)
check("pins carry the keys the report/panel read", all(k in g["pins"][0] for k in ("selected_as", "table_mux", "status", "family", "role", "function")))
check("only the asked family", all(p["family"] == "spi" for p in g["pins"]))
check("never triggers when the pins have TLMM numbers", gf.build(recs, "T", "spi", lambda r: ("x", 5), "spi") is None)
files = gf.make_files(g, "My Proj", "spi", "spi_dts_tool")
check("two files, pinmux + overlay, stamped unverified", [f["role"] for f in files] == ["pinmux", "overlay"] and all("UNVERIFIED" in f["text"] for f in files))
v = gf.verify(files, recs, "spi", no_tlmm)
check("verifier agrees", not v["wrong"] and v["ok"] == 2, v)
check("drive-strength is written from the workbook cell ('1: x4' -> 4)", files[0]["text"].count("drive-strength = <4>;") == 2, files[0]["text"][:600])
badd = [dict(files[0], text=files[0]["text"].replace("drive-strength = <4>;", "drive-strength = <2>;", 1)), files[1]]
check("verifier catches a wrong drive-strength", any("drive-strength" in w for w in gf.verify(badd, recs, "spi", no_tlmm)["wrong"]))
bad = [dict(files[0], text=files[0]["text"].replace('"GPIO_A07"', '"GPIO_A99"', 1)), files[1]]
check("verifier catches a wrong pin", bool(gf.verify(bad, recs, "spi", no_tlmm)["wrong"]))
bad2 = [files[0], dict(files[1], text=files[1]["text"].replace("&gpsb_06_clk", "&nope"))]
check("verifier catches a dangling pinctrl reference", any("nope" in w for w in gf.verify(bad2, recs, "spi", no_tlmm)["wrong"]))
gi = gf.build(recs, "T", "i2c", no_tlmm, "i2c")
fi = gf.make_files(gi, "T", "i2c", "i2c_dts_tool")
m = combined_dts.merge([{"peripheral": "spi", "files": files}, {"peripheral": "i2c", "files": fi}], "T")
check("combined merge: one &pinctrl, one overlay, no conflicts", not m["conflicts"] and len(m["files"]) == 2 and m["files"][0]["text"].count("&pinctrl {") == 1, m["conflicts"])
check("combined merge counts pin states per peripheral", {s["peripheral"]: s["pin_states"] for s in m["sections"]} == {"spi": 2, "i2c": 2}, m["sections"])
check("combined merge says UNVERIFIED", "UNVERIFIED" in m["files"][0]["text"])
def grow(ball, inst, direction, sig):
    return R(ball_name=ball, selected_interface=inst, pinmuxed_name="", pinmux_setting=0, gen5_signal_name=sig, direction=direction,
             pull_enable="0: disable", pull_select="", drive_strength="1: x4", resetvalue="0: low")
ur = [grow("GPIO_A11", "GPIO_A", "1: OUT", "C:VBUS_PWR_EN"), grow("GPIO_A15", "GPIO_A", "0: IN", "C:USB_OC_B"), grow("GPIO_MB10", "I2C_30", "1: OUT", "H:I2C_SCL")]
gu = gf.build_gpio(ur, "T", no_tlmm)
check("USB GPIO preview: plain pins only, bus pins left to their own tab", gu and [p["pin"] for p in gu["pins"]] == ["GPIO_A11", "GPIO_A15"])
uf = gf.make_files(gu, "T", "usb", "usb_dts_tool")
check("USB preview is one pinmux file", [f["role"] for f in uf] == ["pinmux"] and "UNVERIFIED" in uf[0]["text"])
check("USB preview carries drive-strength too", uf[0]["text"].count("drive-strength = <4>;") == 2)
check("USB verifier agrees", not gf.verify_gpio(uf, ur, no_tlmm)["wrong"] and gf.verify_gpio(uf, ur, no_tlmm)["ok"] == 2)
check("USB verifier catches a wrong pin", bool(gf.verify_gpio([dict(uf[0], text=uf[0]["text"].replace('"GPIO_A15"', '"GPIO_A16"'))], ur, no_tlmm)["wrong"]))
check("USB preview never used for TLMM pins", gf.build_gpio(ur, "T", lambda r: ("x", 1)) is None)
# audit of an AI USB suggestion: the real first answer from the gateway had invented compatibles, duplicate node names and guessed polarity
usbp = [{"pin": "GPIO_A11", "signal": "C0:VBUS_PWR_EN_B"}, {"pin": "GPIO_A12", "signal": "C1:VBUS_PWR_EN"}, {"pin": "GPIO_A13", "signal": "C0:VBUS_PWR_EN_B"},
        {"pin": "GPIO_A15", "signal": "C0:USB_OC_B"}, {"pin": "GPIO_MB12", "signal": "H:HUB_RST"}]
bad_ai = """&usb {
  vbus: regulator-fixed { compatible = "regulator-fixed"; enable-gpios = <&gpioA 11 GPIO_ACTIVE_HIGH>; };
  vbus1: regulator-fixed { compatible = "regulator-fixed"; enable-gpios = <&gpioA 12 GPIO_ACTIVE_HIGH>; };
  oc: usb-over-current { compatible = "usb-over-current"; over-current-gpios = <&gpioA 15 GPIO_ACTIVE_LOW>; };
  x: y { reset-gpios = <&gpioZ 7 GPIO_ACTIVE_LOW>; };
};"""
iss = gf.audit_usb(bad_ai, usbp)
check("audit: _B pin wired ACTIVE_HIGH is caught", any("GPIO_A11" in x and "ACTIVE_HIGH" in x for x in iss), iss)
check("audit: a guessed polarity is called a guess", any("GPIO_A12" in x and "guess" in x for x in iss), iss)
check("audit: invented compatible is caught", any("usb-over-current" in x for x in iss), iss)
check("audit: duplicate node names are caught", any("duplicate" in x and "regulator-fixed" in x for x in iss), iss)
check("audit: a pin outside the workbook is caught", any("GPIO_Z07" in x for x in iss), iss)
check("audit: same net on two pins is called out", any("A11" in x and "A13" in x and "same net" in x for x in iss), iss)
good_ai = '&usb { vbus: regulator-fixed { compatible = "regulator-fixed"; enable-gpios = <&gpioA 11 GPIO_ACTIVE_LOW>; }; };'
check("audit: a clean suggestion has no pin/compatible/duplicate problems", not [x for x in gf.audit_usb(good_ai, usbp[:1])], gf.audit_usb(good_ai, usbp[:1]))
# the real second answer: one node with repeated enable-gpios, polarity guesses that WERE marked as guesses
real2 = """usb_power: usb-power {
    compatible = "regulator-fixed";
    enable-gpios = <&gpioA 11 GPIO_ACTIVE_LOW>; /* NEEDS REVIEW: assumed */
    enable-gpios = <&gpioA 12 GPIO_ACTIVE_HIGH>; /* NEEDS REVIEW: polarity not stated by the name */
};"""
iss2 = gf.audit_usb(real2, usbp)
check("audit: repeated property in one node is caught", any("repeats the property enable-gpios" in x for x in iss2), iss2)
check("audit: a polarity guess the AI itself marked is not reported again", not any("GPIO_A12" in x and "guess" in x for x in iss2), iss2)
# AI help: advice only, flagged, never edits a file; a mocked client stands in for the gateway
from app import llm_client
class _M:  # minimal chat-completions stand-in
    def __init__(self, text): self.t = text
    class _C:
        def __init__(s, t): s.t = t
        def create(s, **kw):
            class _R: pass
            r = _R(); r.choices = [type("c", (), {"message": type("m", (), {"content": s.t})()})()]; return r
    @property
    def chat(self): return type("x", (), {"completions": _M._C(self.t)})()
_orig = llm_client.get_client
llm_client.get_client = lambda feature=None: _M("regulator-fixed { /* gpio GPIO_ZZ99 */ };")
h = gf.ai_help("usb", gu["pins"], "T")
check("AI USB suggestion is stamped unverified and flags invented pins", h["status"] == "ok" and "UNVERIFIED" in h["text"] and "GPIO_ZZ99" in h["note"], h)
h2 = gf.ai_help("spi", g["pins"], "T")
check("AI draft for a bus peripheral works the same way", h2["status"] == "ok" and "UNVERIFIED" in h2["text"], h2)
check("AI section renders as report text", "AI suggestion" in "\n".join(gf.ai_section("usb", h)))
llm_client.get_client = lambda feature=None: None
check("no AI configured -> a clear 'not produced' note, no crash", gf.ai_help("usb", gu["pins"], "T")["status"] == "unavailable")
# AI second opinion: only findings with a real pin and a quote that exists in that pin's own row survive
import json as _json
rv_recs = [grow("GPIO_A11", "GPIO_A", "1: OUT", "C:VBUS_PWR_EN_B"), grow("GPIO_A15", "GPIO_A", "0: IN", "C:USB_OC_B")]
rv_pins = [{"pin": "GPIO_A11"}, {"pin": "GPIO_A15"}]
llm_client.get_client = lambda feature=None: _M(_json.dumps({"findings": [
    {"pin": "GPIO_A11", "issue": "active-low enable with pull disabled", "quote": "0: disable"},
    {"pin": "GPIO_A11", "issue": "made-up claim", "quote": "this text is not in the workbook"},
    {"pin": "GPIO_Q99", "issue": "pin that was never sent", "quote": "0: disable"}]}))
rv = gf.ai_review(rv_pins, rv_recs, "T", "&pinctrl {};")
check("review keeps the verified finding", rv["status"] == "ok" and [x["pin"] for x in rv["findings"]] == ["GPIO_A11"], rv)
check("review drops a quote not in the pin's row and an unknown pin - and says why", rv["dropped"] == 2 and all(x["why"] for x in rv["dropped_rows"]), rv)
check("review renders as a report table", "| GPIO_A11 |" in "\n".join(gf.review_section(rv)))
llm_client.get_client = lambda feature=None: _M("not json at all")
check("review survives unreadable AI output", gf.ai_review(rv_pins, rv_recs, "T", "")["status"] == "error")
llm_client.get_client = lambda feature=None: None
check("review without AI configured is a clear note", gf.ai_review(rv_pins, rv_recs, "T", "")["status"] == "unavailable")
llm_client.get_client = _orig
print("FAILED: " + ", ".join(FAILS) if FAILS else "all fallback checks passed")
sys.exit(1 if FAILS else 0)
