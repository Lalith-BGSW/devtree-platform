"""Profile layer + Display engine: rules are data, validated against rows, AI proposal is filtered by Python.  The AI is mocked."""
import os, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import profile as pr, display_generator as dg, llm_client
FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(name)

class R:
    def __init__(self, **f): self.fields = f
def rec(ball, sig, inst="GPIO_A", direction="OUT"): return R(ball_name=ball, gen5_signal_name=sig, selected_interface=inst, direction=direction)
recs = [rec("GPIO_A02", "CPU_VO2_CTRL:INT_B", direction="IN"), rec("GPIO_A03", "CPU_VO2_CTRL:RST_B"), rec("GPIO_B07", "CPU_BL_CTRL:BL_EN"),
        rec("GPIO_B08", "CPU_BL_CTRL:BL_PWM", "PDM_0"), rec("GPIO_B09", "CPU_TP_CTRL:EN"), rec("GPIO_C01", "CPU_USB:VBUS_EN"),
        rec("USB20_DP", "CPU_USB20_0:USB_DP", "USB20"), rec("LVDS0_D0P", "CPU_VO:LVDS_D0_P", "LVDS0"), rec("M0_VDD12", "PWR:U12S_MIPI", "NA"),
        rec("GPIO_A04", "CPU_VO2_CFG_I2C:I2C_SCL", "I2C_03")]
g = lambda r: (None, None)
prof = pr.load()
sel = dg.select(recs, prof, g)
roles = {c["pin"]: c["role"] for c in sel["controls"]}
check("roles come from the profile rules", roles == {"GPIO_A02": "interrupt", "GPIO_A03": "reset", "GPIO_B07": "backlight", "GPIO_B08": "backlight", "GPIO_B09": "enable"}, roles)
check("a non-GPIO function pin keeps its function", [c["function"] for c in sel["controls"] if c["pin"] == "GPIO_B08"] == ["PDM_0"])
check("USB data pins are not display pins", not any("USB" in c["pin"] for c in sel["controls"]) and not any("USB" in d["pin"] for d in sel["dedicated"]))
check("LVDS pads are dedicated, not pinctrl", [d["pin"] for d in sel["dedicated"]] == ["LVDS0_D0P"], sel["dedicated"])
check("power pads are ignored", not any("VDD" in d["pin"] for d in sel["dedicated"] + sel["controls"]))
check("an I2C pin of the panel is left to the I2C tab", [e["pin"] for e in sel["elsewhere"]] == ["GPIO_A04"], sel["elsewhere"])

check("LOCK / PGOOD lines get role 'status'", dg.classify_role("CPU_VO24_CTRL:LOCK", prof)[0] == "status" and dg.classify_role("X:PGOOD", prof)[0] == "status")
q = [rec("I2C_SDA", "CPU_VO01_CFG_I2C_1V8:I2C_SDA", "I2C_QUP0_SE0, QUP0_SE0", "IO"), rec("GPIO_24", "CPU_VO01_CTRL:RST_B")]
sq = dg.select(q, prof, g)
check("a Qualcomm-named bus pad (I2C_QUP0_SE0) of the panel is left to the I2C tab, not counted as a control pin", [e["pin"] for e in sq["elsewhere"]] == ["I2C_SDA"] and [c["pin"] for c in sq["controls"]] == ["GPIO_24"], sq)
p2 = json.loads(json.dumps(prof)); p2["display"]["roles"].insert(0, {"role": "touch", "pattern": "CPU_TP_"})
check("editing a rule changes the result (data, not code)", {c["pin"]: c["role"] for c in dg.select(recs, p2, g)["controls"]}["GPIO_B09"] == "touch")
p3 = json.loads(json.dumps(prof)); p3["display"]["scope"] = ["NOSUCHWORD", "("]
v = pr.validate(p3, recs)
check("validate reports a bad regex and a rule that matches nothing", any("invalid pattern" in e for e in v["errors"]) and any("NOSUCHWORD" in w for w in v["warnings"]), v)
check("the default profile has no error against these rows", pr.validate(prof, recs)["ok"])

reply = json.dumps({"keywords": {"spi": ["SPI_X", "("], "display": ["CPU_VO", "NEVERSEEN"]}, "display": {"scope": ["CTRL"], "roles": [{"role": "reset", "pattern": "RST_B"}, {"role": "bogus", "pattern": "x"}]}})
class _M:
    @property
    def chat(self):
        class C:
            def create(s, **kw):
                class Rr: pass
                r = Rr(); r.choices = [type("c", (), {"message": type("m", (), {"content": reply})()})()]; return r
        return type("x", (), {"completions": C()})()
orig = llm_client.get_client
llm_client.get_client = lambda feature=None: None
check("no AI -> unavailable, no crash", pr.propose(recs, "T")["status"] == "unavailable")
llm_client.get_client = lambda feature=None: _M()
pp = pr.propose(recs, "T")
llm_client.get_client = orig
check("AI proposal keeps only patterns that compile and match a row", pp["status"] == "ok" and pp["profile"]["keywords"].get("display") == ["CPU_VO"] and "spi" not in pp["profile"]["keywords"], pp.get("profile", {}).get("keywords"))
check("invalid roles and dead patterns are listed as dropped", len(pp["dropped"]) >= 3, pp["dropped"])
check("a proposal is never confirmed by itself", pp["profile"]["confirmed"] is False)
import tempfile
pr.DIR = tempfile.mkdtemp()
pr.save(dict(pp["profile"], confirmed=True), "My Project")
check("a saved profile is found by project name and merged over the default", pr.load("my project")["keywords"].get("display") == ["CPU_VO"] and pr.load("my project")["display"]["roles"])
check("without a saved profile the built-in default is used", pr.load("other")["source"] == "built-in default")
from app import ai_rowdraft as ar
pr.activate("my project")
kd = [k.pattern for k in ar.keywords("display")]
check("a profile ADDS its keywords to the built-in ones (an AI proposal never makes the picker narrower)", "CPU_VO" in kd and len(kd) > 1, kd)
pr.set_active(dict(pr.load(), keywords={"display": ["ONLY_ME"]}, replace_defaults=True))
check("replace_defaults makes a profile's list the only one", [k.pattern for k in ar.keywords("display")] == ["ONLY_ME"])
pr.set_active(None)

# ---- primary / secondary columns
from app import ai_rowdraft as ar2
pr.set_active(None)
class R2:
    def __init__(self, **f): self.fields = f
rr = [R2(ball_name="GPIO_A06", selected_interface="GPSB_06", gen5_signal_name="X:SPI_CLK", interfaces="GMAC, UART, I2C"),
      R2(ball_name="GPIO_A07", selected_interface="GPIO_A", gen5_signal_name="Y:SPI_CS_B", interfaces="GMAC, UART, I2C"),
      R2(ball_name="GPIO_B01", selected_interface="GPIO_B", gen5_signal_name="Z:LED", interfaces="GPSB, GMAC")]
rows, n = ar2.candidate_rows(rr, "spi")
conf = {p: c["_confidence"] for p, c in rows}
check("primary column match is high confidence, signal-only match is secondary", conf == {"GPIO_A06": "primary", "GPIO_A07": "secondary"}, conf)
check("primary rows come first", [p for p, _ in rows][0] == "GPIO_A06")
check("a reference column listing every alternate function never selects a row", ar2.candidate_rows(rr, "eth")[0] == [] and "interfaces" not in rows[0][1])
new_layout = [R2(ball_name="P1", Function="SPI0", NetName="SPI_CLK")]
check("a layout with none of the profile's columns still works (everything counts as secondary)", [c["_confidence"] for _p, c in ar2.candidate_rows(new_layout, "spi")[0]] == ["secondary"])
p4 = json.loads(json.dumps(pr.load())); p4["columns"]["primary"] = ["Function"]; p4["columns"]["secondary"] = ["NetName"]
pr.set_active(p4)
check("editing the column map changes the confidence (data, not code)", [c["_confidence"] for _p, c in ar2.candidate_rows(new_layout, "spi")[0]] == ["primary"])
v4 = pr.validate(dict(p4, columns={"primary": ["NoSuchCol"], "secondary": ["NetName"], "ignore": ["("]}), new_layout)
check("validate warns on a missing column and errors on a bad ignore regex", any("NoSuchCol" in w for w in v4["warnings"]) and any("columns.ignore" in e for e in v4["errors"]), v4)
pr.set_active(None)
cr = pr.column_report(rr)
check("column report gives fill count and samples", cr[0]["filled"] == 3 and cr[0]["samples"])
reply2 = json.dumps({"columns": {"primary": ["selected_interface", "Ghost"], "secondary": ["gen5_signal_name"]}})
class _M2(_M):
    @property
    def chat(self):
        class C:
            def create(s, **kw):
                class Rr: pass
                r = Rr(); r.choices = [type("c", (), {"message": type("m", (), {"content": reply2})()})()]; return r
        return type("x", (), {"completions": C()})()
llm_client.get_client = lambda feature=None: _M2()
pp2 = pr.propose(rr, "T")
llm_client.get_client = orig
check("AI column proposal keeps only columns that exist", pp2["profile"]["columns"]["primary"] == ["selected_interface"] and any("Ghost" in d for d in pp2["dropped"]), pp2.get("dropped"))
check("a hand-edited profile with a bad regex / wrong types / a role without pattern is refused with a reason, not a crash",
      pr.problems({"display": {"scope": ["("]}}) and pr.problems({"display": {"roles": "x", "scope": "abc"}}) and pr.problems({"display": {"roles": [{"role": "x"}]}}) and not pr.problems(pr.load()))
# ---- controller-name prefixes come from the profile, not from code
from app import generic_pinmux as gp2
class R3:
    def __init__(self, **f): self.fields = f
xs = [R3(ball_name="P1", selected_interface="XSPI_2", pinmux_setting="1", gen5_signal_name="a:SPI_CLK", pinmuxed_name="SPI_CLK", bias="x")]
check("without a matching profile an unknown controller prefix is not a family", gp2._family("XSPI_2") == (None, None), gp2._family("XSPI_2"))
pr.set_active(dict(pr.load(), families={"spi": ["XSPI"], "uart": ["UART"], "i2c": ["I2C"]}))
check("the active profile's families decide which pins belong to a bus", gp2._family("XSPI_2") == ("spi", 2), gp2._family("XSPI_2"))
import threading
seen = []
t = threading.Thread(target=lambda: seen.append(pr.get_active())); t.start(); t.join()
check("the active profile is per thread (a concurrent request never sees another run's profile)", seen == [None])
pr.set_active(None)
print("FAILED: " + ", ".join(FAILS) if FAILS else "all profile/display checks passed")
sys.exit(1 if FAILS else 0)
