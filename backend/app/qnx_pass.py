"""QNX hypervisor pass-through lines for USB, from values the user supplies (datasheet values are not in the workbook or the BSP).

The tool does not know any address or interrupt number. It parses what it is given, checks it (numbers, overlaps, duplicates, GIC range),
and writes it out in the two QNX styles seen in vendor samples:
  - text:  pass loc mem:<addr>,<size>,rw=<host addr> #comment   /   pass intr gic:<n> #comment
  - dtsi:  passthrough@<addr> { cmd = "pass"; type = "loc"; ... }  /  passthrough-intr@<n> { ... }   (type-loc / type-intr children)

Input (one block per controller, any names):
    [USB0]
    core_base      = 0x0a600000, 0x100000
    hsusb_phy_base = 0x088e2000, 0x180, host=0x088e2000, perms=rwn
    dp_hs_phy_irq  = 521
A line with two numbers is a memory region (address, size); a line with one number is an interrupt.
`name = pdc 9` is an interrupt that arrives through the PDC; the tool adds the SoC's PDC offset (given at generate time). '#' starts a comment.
"""
from __future__ import annotations
import re

GIC_MAX = 1019          # highest valid GIC interrupt ID (SPI range ends at 1019; 1020-1023 are special)
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]*$")


def _num(tok: str):
    tok = tok.strip()
    if not tok:
        return None
    try:
        return int(tok, 16) if tok.lower().startswith("0x") else int(tok, 10)
    except ValueError:
        return None


def parse(spec: str):
    """-> (controllers, problems). controllers = [{name, regions:[{key,addr,size,host,perms}], irqs:[{key,n}]}]"""
    ctrls, problems, cur = [], [], None
    for no, raw in enumerate(spec.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"\[\s*([^\]]+?)\s*\]", line)
        if m:
            if not _NAME.match(m.group(1)):
                problems.append(("error", f"line {no}: controller name '{m.group(1)}' should be letters, digits, '_' or '-'"))
            cur = {"name": m.group(1), "regions": [], "irqs": []}
            ctrls.append(cur)
            continue
        if "=" not in line:
            problems.append(("error", f"line {no}: expected 'name = value', got '{line}'"))
            continue
        if cur is None:
            problems.append(("error", f"line {no}: put a [controller] heading (for example [USB0]) before the values"))
            continue
        key, val = (x.strip() for x in line.split("=", 1))
        if not _NAME.match(key):
            problems.append(("error", f"line {no}: name '{key}' should be letters, digits, '_' or '-'"))
            continue
        parts = [p.strip() for p in val.split(",") if p.strip()]
        opts = {p.split("=", 1)[0].strip().lower(): p.split("=", 1)[1].strip() for p in parts if "=" in p}
        nums = [p for p in parts if "=" not in p]
        pm = re.fullmatch(r"pdc\s+(\S+)", nums[0], re.I) if len(nums) == 1 else None
        if pm:
            pn = _num(pm.group(1))
            if pn is None:
                problems.append(("error", f"line {no}: '{pm.group(1)}' is not a number"))
            else:
                cur["irqs"].append({"key": key, "n": None, "pdc": pn})
        elif len(nums) == 1 and opts.get("size", "").lower() == "any":
            a = _num(nums[0])
            if a is None:
                problems.append(("error", f"line {no}: '{nums[0]}' is not a number"))
            else:      # an address read from a document that gives no size: only the address is compared (Linux base check)
                cur["regions"].append({"key": key, "addr": a, "size": None, "host": a, "perms": "rwn", "perms_given": False, "host_given": False})
        elif len(nums) == 1:
            n = _num(nums[0])
            if n is None:
                problems.append(("error", f"line {no}: '{nums[0]}' is not a number"))
            else:
                cur["irqs"].append({"key": key, "n": n})
        elif len(nums) == 2:
            a, s = _num(nums[0]), _num(nums[1])
            if a is None or s is None:
                problems.append(("error", f"line {no}: address and size must be numbers (0x... or decimal)"))
                continue
            host = _num(opts["host"]) if "host" in opts else a
            if host is None:
                problems.append(("error", f"line {no}: host address '{opts['host']}' is not a number"))
                continue
            perms_given, host_given = "perms" in opts, "host" in opts
            perms = opts.get("perms", "rwn")
            if not re.fullmatch(r"[rwxcmn]+", perms):
                problems.append(("error", f"line {no}: perms '{perms}' should be letters from r, w, x, c, m, n"))
                continue
            cur["regions"].append({"key": key, "addr": a, "size": s, "host": host, "perms": perms,
                                   "perms_given": perms_given, "host_given": host_given})
        else:
            problems.append(("error", f"line {no}: give either one number (interrupt) or 'address, size' (memory region)"))
    return ctrls, problems


def resolve_pdc(ctrls, offset):
    """turn 'pdc N' interrupts into GIC numbers with the SoC's PDC offset; without one they are reported, not guessed"""
    out = []
    for c in ctrls:
        for q in c["irqs"]:
            if q.get("pdc") is not None and q["n"] is None:
                if offset is None:
                    out.append(("error", f"{c['name']} {q['key']}: arrives through the PDC (pdc {q['pdc']}) - enter the PDC offset for your SoC"))
                else:
                    q["n"] = q["pdc"] + offset
    return out


def check(ctrls):
    out = []
    spans = []
    seen_irq = {}
    for c in ctrls:
        if not c["regions"] and not c["irqs"]:
            out.append(("warning", f"{c['name']}: no values given - nothing is passed through for it"))
            continue
        if not c["regions"]:
            out.append(("warning", f"{c['name']}: no memory regions (core base, PHY base) given"))
        if not c["irqs"]:
            out.append(("warning", f"{c['name']}: no interrupts given"))
        for r in c["regions"]:
            if r["size"] is None:
                continue
            if r["size"] <= 0:
                out.append(("error", f"{c['name']} {r['key']}: size must be above zero"))
                continue
            spans.append((r["addr"], r["addr"] + r["size"], f"{c['name']} {r['key']}"))
        for q in c["irqs"]:
            if q["n"] is None:
                continue
            if not 0 <= q["n"] <= GIC_MAX:
                out.append(("error", f"{c['name']} {q['key']}: interrupt {q['n']} is outside the GIC range 0-{GIC_MAX}"))
            who = f"{c['name']} {q['key']}"
            if q["n"] in seen_irq:
                out.append(("warning", f"interrupt {q['n']} is given twice ({seen_irq[q['n']]} and {who}) - check the datasheet"))
            else:
                seen_irq[q["n"]] = who
    spans.sort()
    for (a0, a1, an), (b0, b1, bn) in zip(spans, spans[1:]):
        if b0 < a1:
            out.append(("error", f"memory regions overlap: {an} (0x{a0:x}-0x{a1:x}) and {bn} (0x{b0:x})"))
    return out


def _perm_text(p: str) -> str:
    return "rw" if "w" in p else "r"


def render_text(ctrls) -> str:
    L = []
    for c in ctrls:
        if not (c["regions"] or c["irqs"]):
            continue
        if c["regions"]:
            L.append(f"#{c['name']}")
            for r in c["regions"]:
                L.append(f"pass loc mem:0x{r['addr']:08x},0x{r['size']:x},{_perm_text(r['perms'])}=0x{r['host']:08x} #{c['name']} {r['key']}")
        if c["irqs"]:
            L.append("")
            L.append(f"#{c['name']} Interrupts")
            for q in c["irqs"]:
                L.append(f"pass intr gic:{q['n']}={q['n']} #{c['name']} {q['key']}")
        L.append("")
    return "\n".join(L).rstrip("\n") + "\n"


def render_dtsi(ctrls):
    """-> (type-loc children, type-intr children) as text, to paste inside guest-passthroughs"""
    t = "\t" * 7
    loc, intr = [], []
    for c in ctrls:
        if c["regions"]:
            loc += [f'{t}comment@{c["name"]}-loc{{', f'{t}\tcmd= "comment";', f'{t}\tblock_comment = "{c["name"]}";', f"{t}}};"]
            for r in c["regions"]:
                loc += [f"{t}passthrough@0x{r['addr']:x}{{", f'{t}\tcmd = "pass";', f'{t}\ttype = "loc";',
                        f"{t}\tguest_addr = <0x{r['addr']:x}>;", f"{t}\tsize = <0x{r['size']:x}>;", f'{t}\tperms = "{r["perms"]}";',
                        f"{t}\thost_addr = <0x{r['host']:x}>;", f'{t}\tinline_comment = "{c["name"]} {r["key"]}";', f"{t}}};"]
        if c["irqs"]:
            intr += [f'{t}comment@{c["name"]}-intr{{', f'{t}\tcmd= "comment";', f'{t}\tblock_comment = "{c["name"]}";', f"{t}}};"]
            for q in c["irqs"]:
                intr += [f"{t}passthrough-intr@{q['n']}{{", f'{t}\tcmd = "pass";', f'{t}\ttype = "intr";', f"{t}\tintr = <{q['n']} {q['n']} >;",
                         f'{t}\tinline_comment = "{c["name"]} {q["key"]}";', f"{t}}};"]
    return "\n".join(loc) + ("\n" if loc else ""), "\n".join(intr) + ("\n" if intr else "")


GVM_HEADER = """/*
 * QNX hypervisor guest pass-through (USB only). Generated from the values given to the tool.
 * Device tree is rooted at gvm-<guest_type>_dt; the pass-through nodes sit under guest-passthroughs:
 *   type-loc:  memory regions the guest may access
 *   type-intr: interrupts handed to the guest
 */

"""


def render_gvm(ctrls, guest: str = "guest") -> str:
    """The same nesting as the vendor gvm file, with the USB pass-through nodes only."""
    guest = re.sub(r"[^A-Za-z0-9_\-]", "_", guest.strip() or "guest")
    loc, intr = render_dtsi(ctrls)
    T = "\t"
    out = [GVM_HEADER + "/ {", "    qcom_gvms {", f"{T*3}qcom_gvm1 {{", f"{T*4}gvm-{guest}_dt {{", f"{T*5}guest-passthroughs{{"]
    for name, body in (("type-loc", loc), ("type-intr", intr)):
        out.append(f"{T*6}{name}{{")
        if body:
            out.append(body.rstrip("\n"))
        out.append(f"{T*6}}};")
    out += [f"{T*5}}};", f"{T*4}}};", f"{T*3}}};", "    };", "};", ""]
    return "\n".join(out)


def _strip_comments(t: str) -> str:
    t = re.sub(r"/\*.*?\*/", lambda m: " " * len(m.group(0)), t, flags=re.S)
    return re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), t)


def _block(t: str, open_idx: int):
    """text between the '{' at open_idx and its matching '}' (None if unbalanced)"""
    depth = 0
    for i in range(open_idx, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                return t[open_idx + 1:i]
    return None


def _cells(v: str):
    return [x for x in re.findall(r"<([^>]*)>", v)]


def _reg_pairs(body: str):
    """reg = <a s>, <a s>;  ->  [(a, s), ...]   (one address cell and one size cell per entry, as in the vendor files)"""
    m = re.search(r"(?<![\w-])reg\s*=\s*([^;]*);", body)
    if not m:
        return []
    nums = []
    for cell in _cells(m.group(1)):
        nums += [_num(x) for x in cell.split()]
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2) if nums[i] is not None and nums[i + 1] is not None]


def _names(body: str, prop: str):
    m = re.search(r"(?<![\w-])" + prop + r"\s*=\s*([^;]*);", body)
    return re.findall(r'"([^"]*)"', m.group(1)) if m else []


def extract_linux_usb(text: str, pdc_offset: int | None = None):
    """Read the USB controllers of a Linux USB .dtsi (nodes with reg-names "core_base") and return (spec text, notes).
    Takes: core base, the PHY's "hsusb_phy_base" register, every interrupt of the controller and of its dwc3 child.
    SPI n -> GIC n+32. A PDC interrupt is written as 'name = pdc N' and gets the SoC's PDC offset when you generate (never guessed)."""
    t = _strip_comments(text)
    notes, specs = [], []
    nodes = {}
    for m in re.finditer(r"(?:(\w+)\s*:\s*)?([\w,\-]+)@([0-9a-fA-F]+)\s*\{", t):
        body = _block(t, m.end() - 1)
        if body is not None:
            nodes[m.start()] = (m.group(1), m.group(2), m.group(3), body)
    labels = {lab: (nm, ad, bd) for lab, nm, ad, bd in nodes.values() if lab}
    for lab, nm, ad, body in nodes.values():
        regnames = _names(body.split("{")[0], "reg-names")
        if "core_base" not in regnames:
            continue
        name = (lab or f"{nm}@{ad}").upper()
        lines = [f"[{name}]"]
        regs = _reg_pairs(body.split("{")[0])
        a, sz = regs[regnames.index("core_base")]
        lines.append(f"core_base = 0x{a:x}, 0x{sz:x}")
        # PHY: the label named in the dwc3 child's usb-phy (or any node with hsusb_phy_base)
        phy_labels = re.findall(r"&(\w+)", " ".join(re.findall(r"usb-phy\s*=\s*([^;]*);", body)))
        phy = next((labels[p] for p in phy_labels if p in labels and "hsusb_phy_base" in _names(labels[p][2].split("{")[0], "reg-names")), None)
        if phy:
            pn = _names(phy[2].split("{")[0], "reg-names")
            pr = _reg_pairs(phy[2].split("{")[0])
            pa, ps = pr[pn.index("hsusb_phy_base")]
            lines.append(f"hsusb_phy_base = 0x{pa:x}, 0x{ps:x}")
            extra = [n for n in pn if n != "hsusb_phy_base"]
            if extra:
                notes.append(f"{name}: PHY registers not included: {', '.join(extra)} (add them as 'name = address, size' if the guest needs them)")
        else:
            notes.append(f"{name}: no PHY node with 'hsusb_phy_base' found for this controller")
        # interrupts of the controller (interrupts-extended) and of its dwc3 child
        head = body.split("{")[0]
        ext = re.search(r"interrupts-extended\s*=\s*([^;]*);", head)
        inames = _names(head, "interrupt-names")
        entries = []
        if ext:
            for cell in _cells(ext.group(1)):
                tok = cell.split()
                entries.append(tok)
        for i, tok in enumerate(entries):
            iname = inames[i] if i < len(inames) else f"irq{i}"
            if len(tok) >= 3 and tok[1] == "GIC_SPI" and _num(tok[2]) is not None:
                lines.append(f"{iname} = {_num(tok[2]) + 32}")
            elif len(tok) >= 2 and tok[0] == "&pdc" and _num(tok[1]) is not None:
                if pdc_offset is None:
                    lines.append(f"{iname} = pdc {_num(tok[1])}")
                else:
                    lines.append(f"{iname} = {_num(tok[1]) + pdc_offset}")
            else:
                notes.append(f"{name} {iname}: interrupt '{' '.join(tok)}' not understood - add it by hand")
        for cm in re.finditer(r"(\w[\w,\-]*)@[0-9a-fA-F]+\s*\{", body):
            sub = _block(body, cm.end() - 1)
            if sub is None:
                continue
            im = re.search(r"(?<![\w-])interrupts\s*=\s*([^;]*);", sub)
            if im:
                for cell in _cells(im.group(1)):
                    tok = cell.split()
                    if len(tok) >= 2 and tok[0] == "GIC_SPI" and _num(tok[1]) is not None:
                        lines.append(f"{cm.group(1).split(',')[-1]} = {_num(tok[1]) + 32}")
        if not any("ss_phy" in n for n in inames):
            notes.append(f"{name}: no ss_phy_irq in this node - if the guest needs it (the USB 3 PHY interrupt), add 'ss_phy_irq = <GIC number>' by hand")
        specs.append("\n".join(lines))
    if not specs:
        notes.append("No USB controller found: looked for nodes whose reg-names include core_base.")
    else:
        notes.append("Only the interrupts this file lists are taken. If the datasheet has more for a controller (for example ss_phy_irq), add them by hand as 'name = number' or 'name = pdc N'.")
    return "\n\n".join(specs) + ("\n" if specs else ""), notes


def run(spec: str, guest: str = "guest", pdc_offset: int | None = None) -> dict:
    ctrls, problems = parse(spec)
    problems += resolve_pdc(ctrls, pdc_offset)
    problems += check(ctrls)
    errors = [p for p in problems if p[0] == "error"]
    text = dtsi_loc = dtsi_intr = gvm = ""
    if not errors and any(c["regions"] or c["irqs"] for c in ctrls):
        text = render_text(ctrls)
        dtsi_loc, dtsi_intr = render_dtsi(ctrls)
        gvm = render_gvm(ctrls, guest)
    return {"ok": not errors and bool(text), "text": text, "gvm": gvm, "dtsi_loc": dtsi_loc, "dtsi_intr": dtsi_intr,
            "problems": [{"level": a, "message": b} for a, b in problems],
            "summary": {"controllers": len([c for c in ctrls if c["regions"] or c["irqs"]]),
                        "regions": sum(len(c["regions"]) for c in ctrls), "interrupts": sum(len(c["irqs"]) for c in ctrls)}}
