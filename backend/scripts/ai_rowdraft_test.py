"""Tier 3: AI draft from raw rows when the format could not be mapped.  The AI is mocked; Python's audit is what is tested."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app import ai_rowdraft as ar, generic_fallback as gf, llm_client

FAILS = []
def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(name)

class R:
    def __init__(self, **f): self.fields = f
recs = [R(ball_name="GPIO_A06", gen5_signal_name="X_SPI:SPI_CLK", drive_strength="1: x4", pinmux_setting=6, selected_interface="SQPX_06"),
        R(ball_name="GPIO_A07", gen5_signal_name="X_SPI:SPI_CS_B", drive_strength="0: x1", pinmux_setting=6, selected_interface="SQPX_06"),
        R(ball_name="GPIO_B01", gen5_signal_name="Y:LED", drive_strength="0: x1", pinmux_setting=0, selected_interface="GPIO_B")]
rows, n = ar.candidate_rows(recs, "spi")
check("rows are picked by loose keywords, not by project", [p for p, _ in rows] == ["GPIO_A06", "GPIO_A07"] and n == 2, rows)
check("a peripheral with no related row says so", ar.candidate_rows(recs, "eth")[0] == [])

draft = """/* UNVERIFIED AI DRAFT */
&pinctrl {
	/* a multi-line
	   comment with pins = "GPIO_QQ1"; inside */
	a: a {
		mux { pins = "GPIO_A06", "GPIO_A07", "GPIO_ZZ99"; function = "SQPX_06"; };
		cfg { pins = "GPIO_A06"; drive-strength = <4>; };
		cfg2 { pins = "GPIO_A07"; drive-strength = <7>; };
		cfg3 { pins = "GPIO_A07"; mux = <9>; };
		x { compatible = "made-up"; };
	};
};"""
txt, problems, confirmed = ar.audit(draft, rows)
check("audit flags a pin that is not in the rows", any("GPIO_ZZ99" in p for p in problems) and "UNVERIFIED: not a pin" in txt, problems)
check("audit flags a drive number absent from the pin's row", any("drive-strength 7" in p for p in problems), problems)
check("audit passes a drive number that IS in the row", not any("drive-strength 4" in p for p in problems), problems)
check("audit flags a mux number absent from the row", any("mux 9" in p for p in problems), problems)
check("audit flags an invented compatible", any("made-up" in p for p in problems), problems)
check("audit never annotates inside a multi-line comment", "GPIO_QQ1" in txt and "UNVERIFIED" not in txt.split("GPIO_QQ1")[1].split("\n")[0], txt[:400])
check("audit records the confirmed pins", confirmed == ["GPIO_A06", "GPIO_A07"], confirmed)

class _M:
    def __init__(self, t): self.t = t
    @property
    def chat(self):
        t = self.t
        class C:
            def create(s, **kw):
                class Rr: pass
                r = Rr(); r.choices = [type("c", (), {"message": type("m", (), {"content": t})()})()]; return r
        return type("x", (), {"completions": C()})()
orig = llm_client.get_client
llm_client.get_client = lambda feature=None: None
d0 = ar.draft("spi", recs, "T")
check("no AI configured -> says how many rows looked related, no crash", d0["status"] == "unavailable" and d0["rows"] == 2, d0)
llm_client.get_client = lambda feature=None: _M(draft)
g, info = gf.build_ai(recs, "T", "spi")
check("build_ai gives an engine-shaped, AI-draft-flagged result", g and g["ai_draft"] and g["generic"] and len(g["pins"]) == 2, (g, info))
files = gf.make_files(g, "T", "spi", "spi_dts_tool")
check("the draft file has its own role so Combined never merges it", [f["role"] for f in files] == ["ai_draft"] and "AI DRAFT" in files[0]["text"])
v = gf.verify(files, recs, "spi", lambda r: (None, None))
check("verification reports the audit problems", len(v["wrong"]) == len(problems) and v["ok"] == 2, v)
check("headline is an unverified-AI-draft headline", gf.headline(g, v, 0)[1].startswith("AI DRAFT (unverified)"))
llm_client.get_client = lambda feature=None: _M("")
check("empty AI answer -> no draft, a reason", gf.build_ai(recs, "T", "spi")[0] is None)
llm_client.get_client = orig
from app import combined_dts
m = combined_dts.merge([{"peripheral": "spi", "files": files}], "T")
check("Combined ignores an AI draft file", not m["files"], m["files"])
print("FAILED: " + ", ".join(FAILS) if FAILS else "all AI row-draft checks passed")
sys.exit(1 if FAILS else 0)
