"""The reference-document routes through the real app: upload, read, check with some rows held, forget."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from fastapi.testclient import TestClient
from app.main import app
from app import llm_client
llm_client.get_client = lambda feature: None
c = TestClient(app)
DOC = (" Primary USB Controller Interrupts\n pwr_event_irq   130   power\n irq   133   main\n\nNote: The listed interrupt numbers do not include the offset (offset of 32).\n")
r = c.post("/api/ref/ingest", data={"component": "USB"}, files=[("files", ("d.txt", DOC.encode(), "text/plain"))])
assert r.status_code == 200, r.text
did = r.json()["docs"][0]["doc_id"]
r = c.post("/api/ref/read", json={"component": "USB", "doc_ids": [did], "ai": False})
assert r.status_code == 200 and "pwr_event_irq = 162" in r.json()["spec"], r.text
spec = r.json()["spec"]
assert c.post("/api/ref/search", json={"doc_ids": [did], "query": "main interrupt", "k": 2}).json()["results"]
assert c.post("/api/ref/ingest", data={"component": "NOPE"}, files=[("files", ("d.txt", b"x", "text/plain"))]).status_code == 400
USB = '''&soc {
	usb0: ssusb@a600000 {
		reg = <0x0a600000 0x100000>;
		reg-names = "core_base";
		interrupts-extended = <&intc GIC_SPI 130 IRQ_TYPE_LEVEL_HIGH>;
		interrupt-names = "pwr_event_irq";
		dwc3@a600000 { interrupts = <GIC_SPI 132 IRQ_TYPE_LEVEL_HIGH>; };
	};
};
'''
fs = [("files", ("b.dts", b'#include "u.dtsi"\n', "text/plain")), ("files", ("u.dtsi", USB.encode(), "text/plain"))]
spec = spec.replace("core_base = ", "core_base = ") if "core_base" in spec else "[USB0]\ncore_base = 0xa600000, size=any\n" + spec.split("[USB0]\n", 1)[1]
r = c.post("/api/qnx-check", data={"spec": spec, "base": "b.dts", "format": "linux", "hold": "USB0.dwc3"}, files=fs).json()
rows = {i["id"]: i for i in r["items"]}
assert r["ok"] and rows["USB0.dwc3"]["held"] and not any(f["changed"] for f in r["files"]), r
r = c.post("/api/qnx-check", data={"spec": spec, "base": "b.dts", "format": "linux", "hold": ""}, files=fs).json()
assert any(f["changed"] for f in r["files"]) and r["verify"]["ok"]
assert c.post("/api/ref/forget", json={"doc_ids": [did]}).json()["ok"]
assert c.post("/api/ref/read", json={"component": "USB", "doc_ids": [did], "ai": False}).status_code == 409
print("ref api tests passed")
