"""Workbook settings (profile_tool): inspect/save work on any workbook and 'confirmed' means a person saved it, not the built-in default."""
import os, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..")); sys.path.insert(0, os.path.join(here, "..", "tool"))
import profile_tool as pt
from app import profile as pr
FAILS = []
def check(n, ok, info=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(n)
import types
class R:
    def __init__(s, **f): s.fields = f
recs = [R(ball_name="GPIO_A02", gen5_signal_name="X:INT_B", selected_interface="GPIO_A"), R(ball_name="GPIO_A03", selected_interface="I2C_0")]
orig = pt._u.load_records
pt._u.load_records = lambda e, p: (None, recs, "SOC")
tmp = tempfile.mkdtemp(); pr.DIR = tmp
r = pt.inspect("x", "PROJ")
check("built-in default is not 'confirmed'", r["confirmed"] is False and r["rows"] == 2)
check("column report lists filled columns", any(c["column"] == "ball_name" for c in r["columns"]))
check("missing primary columns are flagged as unfamiliar wording", any("no filled column" in w or "sparse" in w for w in r["unfamiliar"]), r["unfamiliar"])
name = pt.save("PROJ", r["profile"])
r2 = pt.inspect("x", "PROJ")
check("saved profile is confirmed and found by project", r2["confirmed"] and name == "proj.json", (name, r2["profile"].get("source")))
try:
    pt.inspect("x", "PROJ", {"keywords": {"spi": ["("]}}); ok = False
except SystemExit: ok = True
check("a bad regex is refused, not a 500", ok)
pt._u.load_records = orig
print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"); sys.exit(1 if FAILS else 0)
