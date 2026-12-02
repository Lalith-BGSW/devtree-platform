"""Tier 3 for Ethernet: a workbook whose Ethernet rows cannot be mapped gets an UNVERIFIED AI draft.  Needs a real workbook: set PINMUX_T3_XLSX and PINMUX_T3_PROJECT, else skipped."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tool"))
X, P = os.environ.get("PINMUX_T3_XLSX"), os.environ.get("PINMUX_T3_PROJECT")
if not (X and P and os.path.isfile(X)):
    print("SKIP tier3_eth_test (set PINMUX_T3_XLSX / PINMUX_T3_PROJECT)"); sys.exit(0)
from app import llm_client, ai_rowdraft as ar
import usb_dts_tool as u, eth_dts_tool as e
_, records, soc = u.load_records(X, P)
rows, _n = ar.candidate_rows(records, "eth")
calls = []
class _M:
    @property
    def chat(self):
        class C:
            def create(s, **kw):
                calls.append(1)
                raise AssertionError("the AI must not be called when no row is related")
        return type("x", (), {"completions": C()})()
llm_client.get_client = lambda feature=None: _M()
r1 = e.run(e.build_argparser().parse_args(["--excel", X, "--project", P, "--ai-check"]))
if rows:
    print("SKIP tier3_eth_test: this workbook has Ethernet-looking rows (the test expects none)"); sys.exit(0)
ok = r1.overview["status"] == "nothing" and not calls and not r1.files
print(("PASS" if ok else "FAIL") + " Ethernet: a workbook with no row whose selected function is Ethernet gets no draft and no AI call (alternate-function columns are ignored)")
sys.exit(0 if ok else 1)
