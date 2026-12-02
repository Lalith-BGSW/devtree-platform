"""ref_docs on made-up text (the real documents are confidential and never stored in the repo)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import ref_docs as R

TXT = """ Alpha Controller Interrupts

 Interrupt name    Interrupt number   Comments
 wake_irq          489     Only used in deep sleep
 main_irq          133     Main interrupt
                           Suspend
 dma               132     BAM timer

Note: The listed interrupt numbers do not include the offset added by the
interrupt manager (offset of 32).
\f
 Beta Controller Interrupts
 wake_irq          491     Only used in deep sleep
 main_irq          138     Main interrupt

        0x0A800000        BLOCK_B         blk@a800000
        0x0A60D941        Unused
        0x0A600000        BLOCK_A         blk@a600000
"""
pg = R.pages(TXT)
assert len(pg) == 2
t = R.interrupt_tables(pg)
assert [x["title"] for x in t] == ["Alpha", "Beta"], t
assert t[0]["offset"] == 32 and t[1]["offset"] is None, (t[0]["offset"], t[1]["offset"])
assert [(r["name"], r["number"]) for r in t[0]["rows"]] == [("wake_irq", 489), ("main_irq", 133), ("dma", 132)]
assert t[0]["page"] == 1 and t[1]["page"] == 2 and "489" in t[0]["rows"][0]["line"]
m = R.memory_map(pg)
a = next(e for e in m if e["node"] == "blk@a600000")
assert a["addr"] == 0xA600000 and a["size"] == 0xD941, a
assert next(e for e in m if e["node"] == "blk@a800000")["size"] is None
print("ref_docs tests passed")

# icons and control characters that PDFs put in text are not shown in quotes
assert R.clean("pwr_event_irq   130    USB PHY\x07  power") == "pwr_event_irq   130   USB PHY   power", R.clean("pwr_event_irq   130    USB PHY\x07  power")
r = R.interrupt_tables(R.pages(" Alpha Controller Interrupts\n wake_irq   489    note\n"))
assert "" not in r[0]["rows"][0]["line"]
print("clean tests passed")
