"""AI review: the AI proposes line edits to a COPY; Python accepts or refuses each edit; the Python file is never changed.  AI mocked."""
import os, sys, json, types
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..")); sys.path.insert(0, os.path.join(here, "..", "tool"))
from app import ai_review as ar
FAILS = []
def check(n, ok, info=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  -> {info}"))
    if not ok: FAILS.append(n)

T = """&pinctrl {
\tspi_a: spi_a {
\t\tmux {
\t\t\tpins = "P1", "P2";
\t\t\tfunction = "spi";
\t\t};
\t\tconfig {
\t\t\tpins = "P1", "P2";
\t\t\tdrive-strength = <4>;
\t\t};
\t};
};
"""
blob = "P1 P2 P3 SPI"
def run(edits, forbid=()): return ar.apply_edits(T, edits, {"P1", "P2", "P3"}, blob, forbid)
new, res = run([{"op": "replace", "old": "drive-strength = <4>;", "new": "drive-strength = <8>;", "reason": "row says x4"}])
check("exact edit applies with the file's indentation", res[0]["accepted"] and "\t\t\tdrive-strength = <8>;" in new and "<4>" not in new, res)
new, res = run([{"op": "insert_after", "anchor": "function = \"spi\";", "new": "bias-pull-up;", "reason": "x"}])
check("insert_after keeps indentation", res[0]["accepted"] and "\t\t\tbias-pull-up;" in new, new)
new, res = run([{"op": "replace", "old": "pins = \"P1\", \"P2\";", "new": "pins = \"P1\";", "reason": "x"}])
check("an ambiguous line (twice in the file) is refused", not res[0]["accepted"] and "times" in res[0]["why"] and new == T, res)
new, res = run([{"op": "replace", "old": "no such line;", "new": "x;", "reason": "x"}])
check("a missing line is refused", not res[0]["accepted"] and new == T)
new, res = run([{"op": "replace", "old": "function = \"spi\";", "new": "function = \"spi\";\n};", "reason": "x"}])
check("unbalanced braces are refused", not res[0]["accepted"] and "brace" in res[0]["why"] and new == T, res)
new, res = run([{"op": "insert_after", "anchor": "function = \"spi\";", "new": "pins = \"P9\";", "reason": "x"}])
check("a pin the workbook never names is refused", not res[0]["accepted"] and "P9" in res[0]["why"], res)
new, res = run([{"op": "insert_after", "anchor": "function = \"spi\";", "new": "pins = \"P3\";", "reason": "row P3"}])
check("a pin named by a workbook row is accepted", res[0]["accepted"], res)
new, res = ar.apply_edits(T, [{"op": "insert_after", "anchor": "function = \"spi\";", "new": "pins = \"gpio12\";", "reason": ""}], {"P1"}, "GPIO_12 SPI", ())
check("gpioN is accepted when a row names that GPIO number", res[0]["accepted"], res)
new, res = run([{"op": "insert_after", "anchor": "function = \"spi\";", "new": "/* ACME board */", "reason": ""}], ["acme"])
check("project / SoC names are refused", not res[0]["accepted"] and "project" in res[0]["why"], res)
new, res = run([{"op": "rm -rf"}, "junk", {"op": "delete", "old": "drive-strength = <4>;", "reason": "x"}])
check("junk edits are refused, a valid delete still applies", [r["accepted"] for r in res] == [False, False, True] and "drive-strength" not in new, res)
check("diff shows only the change", "-\t\t\tdrive-strength = <4>;" in ar.diff(T, new))
mk = ar.marked(T, new)
check("marked() keeps every line and flags only the change", [m for m, _ in mk].count("-") == 1 and [m for m, _ in mk].count("+") == 0 and len(mk) == len(T.split("\n")), mk[:3])
check("original text object is untouched", "drive-strength = <4>;" in T)


rows = [{"pin": "P1", "drive_strength": "1: x4"}]
new, res = ar.apply_edits(T, [{"op": "replace", "old": "drive-strength = <4>;", "new": "drive-strength = <8>;", "reason": "x", "pin": "P1"}], {"P1", "P2"}, blob, (), rows)
check("an edit that contradicts the row's drive number is refused", not res[0]["accepted"] and "contradicts" in res[0]["why"] and new == T, res)
new, res = ar.apply_edits(T, [{"op": "replace", "old": "drive-strength = <4>;", "new": "drive-strength = <4>; /* ok */", "reason": "x", "pin": "P1"}], {"P1", "P2"}, blob, (), rows)
check("an edit that agrees with the row is accepted", res[0]["accepted"], res)
check("_json_of finds the JSON inside a fenced or chatty reply", ar._json_of('Sure:\n```json\n{"edits": []}\n```') == {"edits": []} and ar._json_of('here {"a": 1} done') == {"a": 1} and ar._json_of("no json") is None)
wide = [{f"c{i}": f"v{i}" for i in range(30)} | {"io_drv_strength": "4: DRV", "direction": "1: OUT", "selected_interface": "USB"}]
wm = ar.rows_markdown(wide, "W")
check("a wide workbook keeps the drive / direction / interface columns and drops the rest", "io_drv_strength" in wm and "direction" in wm and "selected_interface" in wm and "c7" not in wm, wm[:200])
pcT = ar.pin_checks(T.replace('drive-strength = <4>;', 'drive-strength = <10>;\n\t\t\tbias-pull-down;'), [{"ball_name": "P_1", "io_drv_strength": "4: DRV_10_MA", "io_gpio_pull": "1: PULL_DOWN"}, {"ball_name": "P_2", "io_drv_strength": "4: DRV_10_MA", "io_gpio_pull": "1: PULL_DOWN"}])
check("pin_checks matches P1 to P_1, reads DRV_10_MA as 10 and PULL_DOWN as bias-pull-down", pcT["drive"] == {"checked": 2, "bad": []} and pcT["bias"] == {"checked": 2, "bad": []}, pcT)
pcB = ar.pin_checks(T.replace('drive-strength = <4>;', 'bias-pull-up;'), [{"ball_name": "P1", "io_gpio_pull": "1: PULL_DOWN"}])
check("a bias that differs from the row's pull text is reported", pcB["bias"]["checked"] == 1 and len(pcB["bias"]["bad"]) == 1, pcB)
OV = "&usb_1 {\n\tpinctrl-0 = <&spi_a &ghost>;\n};\n"
_g2, spec2 = ar.load_guide("x")
fo = ar.facts_and_checks(OV, spec2, blob, 3, 0, T)
rc = [c for c in fo["checks"] if "pinctrl reference" in c["label"]]
check("an overlay file counts its &label nodes and flags a pinctrl reference the pin-state file does not define", fo["facts"]["nodes"] == 1 and rc and rc[0]["ok"] is False and "ghost" in rc[0]["detail"], fo)
pcE = ar.pin_checks(T.replace('drive-strength = <4>;', 'bias-disable;'), [{"ball_name": "P1", "pull_enable": "0: disable", "pull_select": "0: Pull-down"}])
check("a pull-enable = 0 column wins over a leftover pull-down select", pcE["bias"] == {"checked": 1, "bad": []}, pcE)
pcE2 = ar.pin_checks(T.replace('drive-strength = <4>;', 'bias-pull-down;'), [{"ball_name": "P1", "pull_enable": "1: enable", "pull_select": "0: Pull-down"}])
check("with pull enabled the pull select decides", pcE2["bias"] == {"checked": 1, "bad": []}, pcE2)
# evidence: markdown tables, guide, Python facts, chunking, self-test helper
md = ar.rows_markdown([{"pin_no": "B1", "drive": "x4|x8", "python_reason": "r"}], "Rows")
check("rows_markdown is a table with the workbook's column names and Python's reason", "|---|---|---|" in md and "| pin_no | drive | python_reason |" in md and "x4/x8" in md, md)
check("rows_markdown handles no rows", "(none)" in ar.rows_markdown([], "Rows"))
g, spec = ar.load_guide("nothing_named_like_this")
check("the default guide loads with its machine-readable checks", "Review guide" in g and spec.get("blocks"), spec)
fc = ar.facts_and_checks(T, spec, blob, 3, 1)
check("Python facts count nodes and pins", fc["facts"] == {"rows": 3, "nodes": 1, "pins": 2, "left": 1}, fc["facts"])
check("format checks pass on a good file", all(c["ok"] for c in fc["checks"]), fc["checks"])
bad = T.replace('function = "spi";', "")
check("a mux block without function fails the format check", any(c["ok"] is False for c in ar.facts_and_checks(bad, spec, blob, 3, 1)["checks"]))
check("a pin the workbook does not have fails the pin check", ar.facts_and_checks(T, spec, "P1", 1, 0)["checks"][-1]["ok"] is False)
long = "&pinctrl {\n" + "".join(f"\tn{i}: n{i} {{\n\t\tmux {{\n\t\t\tpins = \"P{i}\";\n\t\t\tfunction = \"spi\";\n\t\t}};\n\t}};\n" for i in range(400)) + "};\n"
cs = ar.chunks(long, 9000)
check("a long file is split and every piece stays under the call size", len(cs) > 1 and max(len(c) for c in cs) < 14000 and "".join(c + "\n" for c in cs).replace("\n\n", "\n").count("pins =") == 400, [len(c) for c in cs][:5])
b = ar.break_line(T)
check("break_line makes one property wrong and unique", b and b[2].strip() not in [l.strip() for l in T.split("\n")] and b[0].count(b[2].strip()) == 1, b)
check("break_line gives up when there is nothing to break", ar.break_line("&pinctrl {\n};\n") is None)

# repeated line: the AI names a pin, Python finds the right occurrence
R = "&pinctrl {\n" + "".join(f"\tn{i}: n{i} {{\n\t\tmux {{\n\t\t\tpins = \"Q{i}\";\n\t\t\tfunction = \"spi\";\n\t\t}};\n\t\tconfig {{\n\t\t\tpins = \"Q{i}\";\n\t\t\tdrive-strength = <1>;\n\t\t}};\n\t}};\n" for i in (1, 2)) + "};\n"
new, res = ar.apply_edits(R, [{"op": "replace", "old": "drive-strength = <1>;", "new": "drive-strength = <4>;", "reason": "x"}], {"Q1", "Q2"}, "Q1 Q2", ())
check("a repeated line without a pin is still refused", not res[0]["accepted"] and "times" in res[0]["why"])
new, res = ar.apply_edits(R, [{"op": "replace", "old": "drive-strength = <1>;", "new": "drive-strength = <4>;", "pin": "Q2", "reason": "x"}], {"Q1", "Q2"}, "Q1 Q2", ())
i1, i2 = new.index("n1:"), new.index("n2:")
check("with a pin, the occurrence in that pin's node is the one edited", res[0]["accepted"] and "<4>" not in new[i1:i2] and "<4>" in new[i2:] and new.count("<1>") == 1, res)
new, res = ar.apply_edits(R, [{"op": "replace", "old": "drive-strength = <1>;", "new": "drive-strength = <4>;", "pin": "NOPE", "reason": "x"}], {"Q1", "Q2"}, "Q1 Q2", ())
check("an unknown pin scope is refused", not res[0]["accepted"])
rows = [{"pin": "Q1", "drive": "1: x1"}, {"pin": "Q2", "drive": "2: x4"}]
pc = ar.pin_checks(R, rows)
check("Python cross-check finds the one real drive difference", pc["drive"]["checked"] == 2 and len(pc["drive"]["bad"]) == 1 and "Q2" in pc["drive"]["bad"][0], pc)
good = ar.pin_checks(R, [{"pin": "Q1", "drive": "3: x1"}, {"pin": "Q2", "drive": "1mA"}])
check("a false AI claim about drive is disputed when Python finds no difference", "no difference" in ar.dispute({"check": "drive-strength matches", "detail": "GPIO should be <4>"}, good), good)
check("an index before the value ('1: x4') is not read as the value", ar._drive_num("1: x4") == "4" and ar._drive_num("4mA") == "4" and ar._drive_num("level 3") is None)
check("a true AI claim is not disputed", "also finds" in ar.dispute({"check": "drive-strength", "detail": "x"}, pc))
check("claims Python cannot cross-check are left alone", ar.dispute({"check": "bias", "detail": "x"}, good) == "")

# end to end with the real tools (mocked AI) when a workbook is present
X = os.environ.get("PINMUX_T3_XLSX") or "/mnt/user-data/attachments/5345743e-5162-5c76-a3c8-876da9f37e69/6edbb5d7-Suzuki_DAX_TCC8050_Dolphin3_PinMux_2.xlsm"
PROJ = os.environ.get("PINMUX_T3_PROJECT") or "A0_sample"
if os.path.exists(X):
    import ai_review_tool as rt
    from app import llm_client, profile as pr
    py = rt.run_kind(X, PROJ, "spi")
    name, text = next(iter(py.items()))
    cnt = {}
    for l in text.split("\n"): cnt[l.strip()] = cnt.get(l.strip(), 0) + 1
    uniq = next(l.strip() for l in text.split("\n") if l.strip() and cnt[l.strip()] == 1 and not l.strip().startswith("/*") and "{" not in l)
    class Fake:
        def __init__(s, t): s.t = t; s.chat = types.SimpleNamespace(completions=s)
        def create(s, **k): return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=s.t))])
    llm_client.get_client = lambda feature="x": Fake(json.dumps({"edits": [{"op": "insert_after", "anchor": uniq, "new": "/* reviewed against workbook row */", "reason": "demo"}], "notes": ""}))
    r = rt.review(X, PROJ, "spi", "check")
    f = r["files"][0]
    check("review returns the Python file unchanged and an AI copy", r["status"] == "ok" and f["python"] == text and f["ai_copy"] and "AI-CORRECTED COPY" in f["ai_copy"] and f["accepted"] == 1, r["notes"])
    ev = f["evidence"]
    check("review returns Python facts, format checks, data md and guide md", ev["facts"]["rows"] > 0 and ev["facts"]["pins"] > 0 and ev["checks"] and "| " in ev["data_md"] and "Review guide" in ev["guide_md"], ev["facts"])
    llm_client.get_client = lambda feature="x": Fake(json.dumps({"checklist": [{"check": "pins", "result": "ok", "detail": "compared"}, {"check": "x", "result": "bogus"}], "edits": [], "notes": ""}))
    r2 = rt.review(X, PROJ, "spi", "")
    check("the AI checklist is kept, junk results dropped, and an empty edit list means no AI copy", r2["files"][0]["evidence"]["ai_checklist"] == [{"check": "pins", "result": "ok", "detail": "compared", "disputed": ""}] and r2["files"][0]["ai_copy"] is None)
    # self-test: a lenient AI misses, an AI that restores the original line is caught
    st_lenient = rt.self_test(X, PROJ, "spi")
    check("self-test says missed for an AI that changes nothing", st_lenient["status"] == "ok" and st_lenient["result"] == "missed", st_lenient)
    def smart(feature="x"):
        class S(Fake):
            def create(s, **k):
                user = k["messages"][1]["content"]
                bl = st_lenient["broken"]
                return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=json.dumps({"edits": [{"op": "replace", "old": bl, "new": st_lenient["original"], "reason": "row"}]}) if bl in user else "{}"))])
        return S("")
    llm_client.get_client = smart
    st_ok = rt.self_test(X, PROJ, "spi")
    check("self-test says caught when the AI restores the original line", st_ok["status"] == "ok" and st_ok["result"] == "caught", st_ok)
    # a controller-only file (no pins anywhere) is reviewed against the peripheral's keyword rows, not skipped
    llm_client.get_client = lambda feature="x": Fake(json.dumps({"checklist": [{"check": "mode", "result": "ok", "detail": "d"}], "edits": []}))
    _r = rt.review(X, PROJ, "spi", "", True, {"x_controller.dts": '&spi_ctrl {\n\tstatus = "okay";\n};\n'})
    check("a controller-only file gets the peripheral's own rows and is reviewed", _r["files"][0]["state"] == "reviewed" and _r["files"][0]["evidence"]["facts"]["rows"] > 0, _r["files"][0]["evidence"]["facts"])
    llm_client.get_client = lambda feature="x": None
    check("without AI nothing is returned and the reason is given", rt.review(X, PROJ, "spi")["status"] == "unavailable")
print("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"); sys.exit(1 if FAILS else 0)
