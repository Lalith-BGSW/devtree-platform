"""AI helpers for the base-DTS check, with a fake model: every answer is kept only if Python can confirm it."""
import json, os, sys
from types import SimpleNamespace
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import dts_ai as A, llm_client

FAILS = []
def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: FAILS.append(name)

def fake(reply):
    def get_client(feature):
        def create(**kw):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply if isinstance(reply, str) else json.dumps(reply)))], usage={})
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    llm_client.get_client = get_client

RES = {"summary": {"ok": 4, "wrong": 1, "missing": 1, "decision": 0}, "verify": {"ok": True, "pending": []},
       "items": [{"label": "USB0 core_base", "status": "wrong", "detail": "0x100000 -> 0x200000"}], "missing_includes": [{"file": "a.dtsi", "include": "gone.dtsi"}]}

# AI off: the Python text is returned alone
llm_client.get_client = lambda feature: None
r = A.summary(RES)
check("summary without AI gives the Python text", r["status"] == "off" and "4 item(s) already match" in r["python"] and r["text"] == "")
check("review without AI is off, not an error", A.review({"f": "+x"})["status"] == "off")
check("values without AI is off", A.values_from_text("x")["status"] == "off")

# summary: wording kept only if it adds no numbers
fake({"text": "Four items matched, one size was corrected and one interrupt is not found."})
check("summary with the same numbers is kept", A.summary(RES)["status"] == "ok")
fake({"text": "Seven items matched."})
check("summary with a new number is dropped", A.summary(RES)["status"] == "dropped")

# review: quote must be in the diff
D = {"a.dtsi": "-\t0x100000\n+\t0x200000\n+ <&pdc 6 IRQ_TYPE_EDGE_RISING>"}
fake({"concerns": [{"file": "a.dtsi", "quote": "IRQ_TYPE_EDGE_RISING", "concern": "type assumed"}, {"file": "a.dtsi", "quote": "not in the diff", "concern": "x"},
                   {"file": "zzz.dtsi", "quote": "0x200000", "concern": "y"}]})
r = A.review(D)
check("review keeps only concerns whose quote is in the diff", len(r["concerns"]) == 1 and "2 remark" in r["note"])
check("review of nothing", A.review({})["status"] == "none")

# gaps
INV = [{"label": "uart1", "name": "serial@1", "compatible": "qcom,geni-uart", "file": "f"}, {"label": "usb0", "name": "ssusb@2", "compatible": "snps,dwc3", "file": "f"}]
fake({"hints": [{"label": "uart1", "component": "UART", "quote": "qcom,geni-uart"}, {"label": "uart1", "component": "UART", "quote": "made up"}, {"label": "nope", "component": "X", "quote": "snps,dwc3"}]})
r = A.gaps(INV, ["USB0"])
check("gaps: covered nodes are not listed", [n["label"] for n in r["nodes"]] == ["uart1"])
check("gaps: only hints with a real quote and label stay", len(r["hints"]) == 1 and r["hints"][0]["label"] == "uart1")

# names: address match is Python's; the AI is only asked about the rest and must use a listed label
fake({"pairs": [{"name": "USB2", "label": "USB_2", "why": "ordinal"}, {"name": "USB3", "label": "INVENTED", "why": ""}]})
r = A.match_names([{"name": "USB1", "addr": 0xA800000}, {"name": "USB2", "addr": None}, {"name": "USB3", "addr": None}],
                  [{"label": "U1", "addr": 0xA800000, "file": "f"}, {"label": "USB_2", "addr": 0xB000000, "file": "f"}])
check("names: address match by Python", r["pairs"]["USB1"]["by"] == "python" and r["pairs"]["USB1"]["label"] == "U1")
check("names: AI label must be on the list", r["pairs"].get("USB2", {}).get("by") == "ai" and "USB3" not in r["pairs"])

# values: numbers must come from the text
TXT = "USB0 core base 0xA600000 size 0x100000; DP interrupt 521"
fake({"spec": "[USB0]\ncore_base = 0xA600000, 0x100000\ndp = 521\nsneaky = 999"})
r = A.values_from_text(TXT)
check("values: a line with a number not in the text is dropped", "sneaky" not in r["spec"] and len(r["dropped"]) == 1 and "dp = 521" in r["spec"])
check("values: the kept spec passes the normal parser", not any(p["level"] == "error" for p in r["problems"]))

# place
fake({"file": "b.dtsi", "why": "holds the other interrupts"})
check("place: answer on the list is kept", A.pick_place("x", ["a.dtsi", "b.dtsi"])["file"] == "b.dtsi")
fake({"file": "zzz", "why": ""})
check("place: answer not on the list is dropped", A.pick_place("x", ["a.dtsi", "b.dtsi"])["file"] == "")
fake("not json at all")
check("bad JSON is reported, not raised", A.review(D)["status"] == "error")
print("FAILED: " + ", ".join(FAILS) if FAILS else "all dts_ai tests passed")
sys.exit(1 if FAILS else 0)
