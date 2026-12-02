"""ref_index on made-up pages"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ref_index as X

assert "pwr" in X.tokens("pwr_event_irq") and "pwr_event_irq" in X.tokens("PWR_EVENT_IRQ")
assert "a600000" in X.tokens("0x0A600000") and "a600000" in X.tokens("ssusb@a600000") and "ssusb" in X.tokens("ssusb@a600000")
A = "Interrupts\n wake_irq   489   wake up from deep sleep\n main_irq   133   main interrupt\n"
B = "Clocks\n core_clk   200 MHz   main clock\n"
C = "Interrupts\n wake_irq   600   other device\n"
pgs = {"one": [A, B], "two": [C]}
chunks = [c for d, p in pgs.items() for c in X.chunk_pages(p, d)]
idx = X.Index(chunks)
r = idx.search("wake irq number", 3)
assert r and r[0]["text"].count("wake_irq") and {x["doc"] for x in r} == {"one", "two"}, r
r = idx.search("wake irq number", 3, docs={"one"})
assert all(x["doc"] == "one" for x in r) and r[0]["page"] == 1 and "489" in r[0]["text"], r
assert idx.search("zzz nothing", 3) == []
big = ["\n".join(f"line {i} filler words here" for i in range(120))]
cs = X.chunk_pages(big, "d", size=300, overlap=80)
assert len(cs) > 3 and all(len(c["text"]) < 450 for c in cs) and cs[0]["page"] == 1
print("ref_index tests passed")
