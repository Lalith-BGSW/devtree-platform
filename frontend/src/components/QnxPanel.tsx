import { useState } from "react";
import { qnxPass, qnxExtract, downloadTextAsFile, copyText } from "../api/client";
import type { QnxPassResponse } from "../api/client";

const EXAMPLE = `# One block per controller. Replace every number with your datasheet value.
[USB0]
core_base      = 0x0a600000, 0x100000
hsusb_phy_base = 0x088e2000, 0x180
ss_phy_irq     = 518
dp_hs_phy_irq  = 521
pwr_event_irq  = 162
dm_hs_phy_irq  = 520
dwc3           = 165
`;

const HELP = `[USB0]
core_base      = <address>, <size>
hsusb_phy_base = <address>, <size>
dp_hs_phy_irq  = <gic number>
...`;

export interface QnxValues {
  spec: string; setSpec: (v: string) => void;
  pdc: string; setPdc: (v: string) => void;
  guest: string; setGuest: (v: string) => void;
}

export function QnxPanel({ spec, setSpec, pdc, setPdc, guest, setGuest, mode = "full" }: QnxValues & { mode?: "values" | "full" }) {
  const valuesOnly = mode === "values";
  const [res, setRes] = useState<QnxPassResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<"gvm" | "loc" | "intr" | "text">("gvm");
  const [notes, setNotes] = useState<string[]>([]);
  const [readName, setReadName] = useState("");
  const [copied, setCopied] = useState(false);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setRes(await qnxPass(spec, guest, pdc));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate.");
    } finally {
      setBusy(false);
    }
  }

  const shown = !res ? "" : view === "gvm" ? res.gvm : view === "loc" ? res.dtsi_loc : view === "intr" ? res.dtsi_intr : res.text;
  const fname = view === "gvm" ? `gvm-${guest || "guest"}_usb_passthrough.dtsi` : view === "loc" ? "usb_passthrough_type-loc.dtsi"
    : view === "intr" ? "usb_passthrough_type-intr.dtsi" : "usb_passthrough.txt";

  async function readFile(f: File | undefined) {
    if (!f) return;
    setError(null);
    try {
      const r = await qnxExtract(await f.text(), "");
      setSpec(r.spec);
      setNotes(r.notes);
      setReadName(f.name);
      setRes(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not read the file.");
    }
  }

  async function copy() {
    if (!await copyText(shown)) {
      setError("Copy failed. Select the text and press Ctrl+C, or download the file.");
      return;
    }
    setError(null);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className={valuesOnly ? "" : "panel"}>
      {!valuesOnly && <p className="muted" style={{ marginTop: 0, maxWidth: "68ch" }}>
        QNX pass-through for USB, as a gvm .dtsi (same layout as the vendor guest file) and as plain pass lines. Read the values from a Linux USB
        .dtsi or type them. The app checks them (numbers, overlapping regions, repeated interrupts, GIC range). Nothing here is read from the workbook.
      </p>}
      {error && <div className="error-banner">{error}</div>}

      <div style={{ display: "grid", gridTemplateColumns: valuesOnly ? "minmax(0, 2fr) minmax(0, 1fr)" : "minmax(0, 2fr) minmax(0, 1fr) minmax(0, 1fr)", gap: 16, marginBottom: 12, alignItems: "start" }}>
        <div>
          <div className="muted small" style={{ marginBottom: 4 }}>Linux USB .dtsi to read the values from (optional)</div>
          <input type="file" accept=".dts,.dtsi" onChange={(e) => { readFile(e.target.files?.[0]); e.target.value = ""; }} />
          <div className="muted small" style={{ marginTop: 4 }}>
            Reads core base, PHY base and every interrupt the file lists. SPI n becomes n + 32; PDC interrupts are written "pdc N". Add any the
            file does not list, for example ss_phy_irq = pdc 6.
          </div>
        </div>
        <div>
          <div className="muted small" style={{ marginBottom: 4 }}>PDC offset (for "pdc N")</div>
          <input type="text" value={pdc} onChange={(e) => setPdc(e.target.value)} placeholder="e.g. 512" style={{ maxWidth: 140 }} />
          <div className="muted small" style={{ marginTop: 4 }}>{valuesOnly ? "Needed only to compare a plain GIC number with a PDC pin." : 'Added to each "pdc N" on Generate.'}</div>
        </div>
        {!valuesOnly && (
          <div>
            <div className="muted small" style={{ marginBottom: 4 }}>Guest name (file name)</div>
            <input type="text" value={guest} onChange={(e) => setGuest(e.target.value)} placeholder="e.g. la" style={{ maxWidth: 140 }} />
          </div>
        )}
      </div>
      {readName && <p className="muted small" style={{ margin: "0 0 6px" }}>Values read from {readName}. Check them, edit if needed, then generate.</p>}
      {notes.map((n, i) => (
        <div key={i} className="validation-item warning" style={{ marginBottom: 4 }}><span className="rule">note</span><span>{n}</span></div>
      ))}
      <div className="btn-row" style={{ marginTop: 8 }}>
        <button className="btn" onClick={() => { setSpec(EXAMPLE); setNotes([]); setReadName(""); }}>Insert example layout</button>
        {spec && <button className="btn" onClick={() => { setSpec(""); setRes(null); setNotes([]); setReadName(""); }}>Clear</button>}
      </div>
      <textarea
        value={spec}
        onChange={(e) => setSpec(e.target.value)}
        rows={14}
        spellCheck={false}
        placeholder={HELP}
        style={{ width: "100%", fontFamily: "monospace", fontSize: 12, boxSizing: "border-box", marginTop: 8 }}
      />
      <p className="muted small" style={{ margin: "6px 0 0" }}>
        Two numbers on a line are a memory region (address, size; optional <code>host=0x…</code> and <code>perms=rwn</code>). One number is an interrupt; <code>pdc N</code> is a PDC interrupt (the offset below is added).
      </p>
      {!valuesOnly && (
        <div className="btn-row">
          <button className="btn btn-primary" onClick={run} disabled={busy || !spec.trim()}>{busy ? "Generating…" : "Generate"}</button>
        </div>
      )}

      {!valuesOnly && res && (
        <div style={{ marginTop: 20 }} aria-live="polite">
          {res.problems.map((p, i) => (
            <div key={i} className={`validation-item ${p.level === "warning" ? "warning" : ""}`} style={{ marginBottom: 4 }}>
              <span className="rule">{p.level}</span><span>{p.message}</span>
            </div>
          ))}
          {res.ok ? (
            <>
              <p className="muted" style={{ margin: "8px 0" }}>
                {res.summary.controllers} controller(s), {res.summary.regions} memory region(s), {res.summary.interrupts} interrupt(s). Values are
                copied as given; nothing was checked against a datasheet.
              </p>
              <div className="btn-row" style={{ marginTop: 0 }}>
                <button className={`btn ${view === "gvm" ? "btn-primary" : ""}`} onClick={() => setView("gvm")}>gvm .dtsi</button>
                <button className={`btn ${view === "loc" ? "btn-primary" : ""}`} onClick={() => setView("loc")}>type-loc only</button>
                <button className={`btn ${view === "intr" ? "btn-primary" : ""}`} onClick={() => setView("intr")}>type-intr only</button>
                <button className={`btn ${view === "text" ? "btn-primary" : ""}`} onClick={() => setView("text")}>pass lines</button>
              </div>
              <div className="code-wrap"><pre className="dts-preview">{shown || "(none)"}</pre></div>
              <div className="btn-row">
                <button className="btn" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
                <button className="btn btn-primary" onClick={() => downloadTextAsFile(fname, shown)}>Download</button>
              </div>
            </>
          ) : (
            <p className="muted">Nothing was written. Fix the errors above and generate again.</p>
          )}
        </div>
      )}
    </div>
  );
}
