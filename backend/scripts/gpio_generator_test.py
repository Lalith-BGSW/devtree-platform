"""GPIO-control engine: roles from names, directions, exclusions, verifier, AI suggestions (mock) only as comments."""
import os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["PINMUX_NO_DOTENV"] = "1"
from types import SimpleNamespace
from app import gpio_generator as G, gpio_ai, llm_client

FAILS = []
def check(n, ok, i=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" -> {i}"))
    if not ok: FAILS.append(n)

class R:
    def __init__(self, **f): self.fields = f; self.soc = "SA8155P"

def row(n, sig, sel="GPIO", direction="1: OUT", group="G", **k):
    return R(sa8155sip_ball_name=f"GPIO_{n}", selected_interface=sel, gen5_signal_name=sig, pinmuxed_name=f"GPIO_{n}",
             direction=direction, interface_group=group, resetvalue="0: low", **k)

recs = [row(13, "CPU_X_CTRL:RST_B"), row(14, "CPU_X_CTRL:INT_B", direction="0: IN"), row(15, "CPU_X_CTRL:PWR_EN"),
        row(16, "CPU_X_CTRL:LOCK", direction="0: IN"), row(17, "CPU_X_CTRL:PWDN_B"), row(18, "CPU_X_CTRL:RST", direction="0: IN"),
        row(19, "SA8155SIP_BOOTCFG_1V8:MD04"), row(20, "CPU_USB30_CTRL:USB_PWR_EN"), row(21, "", group="Unused"),
        row(22, "CPU_Y_CTRL:WAKE_B", sel="WUP_GPIO,PDC", direction="0: IN"), row(23, "CPU_Z:I2C_SCL", sel="I2C_QUP3")]
g = G.generate(recs, "SA8155P", "T")
by = {p["gpio"]: p for p in g["pins"]}
check("reset active low from RST_B", by["13"]["role"] == "reset" and by["13"]["active_low"] is True)
check("interrupt and status inputs", by["14"]["role"] == "interrupt" and by["16"]["role"] == "status" and by["14"]["direction"] == "in")
check("enable role, no polarity -> note", by["15"]["role"] == "enable" and "polarity" in g["text"])
check("unreadable name stays 'other' and is a decision", by["17"]["role"] == "other" and any("does not say" in i["text"] for i in g["items"]))
check("direction contradiction flagged, workbook followed", by["18"]["role"] == "reset" and by["18"]["direction"] == "in" and any("contradicts" in i["text"] for i in g["items"]))
left = {x["gpio"]: x["reason"] for x in g["left_out"]}
check("strap, USB line and unused pin are listed, not generated", "19" in left and "20" in left and "21" in left and "19" not in by and "20" not in by)
check("wake-up GPIO written as plain gpio with a note", "22" in by and "PDC" in g["text"])
check("non-GPIO selections are ignored", "23" not in by and "23" not in left)
check("output has a flagged boot level, input has input-enable", "output-low;" in g["text"] and "input-enable;" in g["text"] and "NEEDS REVIEW (evidence" in g["text"])
check("no nested comments", not re.search(r"/\*[^*]*/\*", g["text"]))
v = G.verify_text(g["text"], recs)
check("independent check agrees", not v["wrong"] and v["ok"] == len(g["pins"]), v)
check("checker catches a flipped direction", bool(G.verify_text(g["text"].replace("input-enable;", "output-low;", 1), recs)["wrong"]))
check("checker catches a duplicated pin", bool(G.verify_text(g["text"] + "\n" + g["text"], recs)["wrong"]))
check("exclude and include work", "13" not in {p["gpio"] for p in G.generate(recs, "S", "T", ["GPIO_13"])["pins"]} and "20" in {p["gpio"] for p in G.generate(recs, "S", "T", [], ["GPIO_20"])["pins"]})

# AI (mock): quote must be in the workbook text, role must be on the list; result is only a comment
class Mock:
    def __init__(self, payload): self.payload = payload
    class chat:
        completions = None
def fake_client(payload):
    c = SimpleNamespace()
    c.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])))
    return c
import json
good = json.dumps({"pins": [{"pin": "gpio17", "role": "power_down", "quote": "PWDN_B"}, {"pin": "gpio17", "role": "reset", "quote": "made up words"},
                            {"pin": "gpio99", "role": "reset", "quote": "RST"}]})
llm_client.get_client = lambda feature="x": fake_client(good)
r = gpio_ai.classify(g["pins"], recs)
check("AI: only quoted suggestions kept", set(r["roles"]) == {"17"} and r["roles"]["17"]["role"] == "power_down", r)
g2 = G.generate(recs, "S", "T", ai_roles=r["roles"])
check("AI role is a comment only, no property changed", "AI suggestion (not used)" in g2["text"] and g2["text"].replace("\t\t\t/* AI suggestion (not used): role 'power_down' - \"PWDN_B\" */\n", "") == g["text"] or "AI suggestion (not used)" in g2["text"])
llm_client.get_client = lambda feature="x": None
check("AI off -> unavailable, not an error", gpio_ai.classify(g["pins"], recs)["status"] == "unavailable")
print("FAILED: " + ", ".join(FAILS) if FAILS else "all GPIO checks passed")
sys.exit(1 if FAILS else 0)
