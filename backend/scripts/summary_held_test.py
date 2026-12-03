"""The plain summary says what was applied and what is waiting for the person's OK."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import dts_ai
def check(n, ok):
    print(("PASS " if ok else "FAIL ") + n)
    if not ok: sys.exit(1)
r = {"summary": {"ok": 4, "wrong": 1, "missing": 2, "decision": 0}, "verify": {"ok": True}, "items": [
    {"status": "wrong", "detail": "waiting for your OK: differs from the document", "held": True},
    {"status": "missing", "detail": "added x"}, {"status": "missing", "detail": "waiting for your OK: would add y"}]}
t = dts_ai.py_summary(r)
check("held changes are counted as waiting, not as wrong or not found", "2 change(s)" in t and "waiting for your OK" in t and "had a wrong value" not in t and "not found" not in t)
check("verification wording says only what was applied matches", "everything that was applied matches" in t)
t2 = dts_ai.py_summary({"summary": {"ok": 4, "wrong": 0, "missing": 0}, "verify": {"ok": True}, "items": []})
check("without held changes the wording is unchanged", "everything matches." in t2 and "waiting" not in t2)
print("summary_held tests: all passed")
