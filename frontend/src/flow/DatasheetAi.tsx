import { useState } from "react";
import { dtsAi } from "../api/client";
import { useAi } from "../components/AiContext";

interface Resp { status: string; spec: string; dropped: string[]; problems: { level: string; message: string }[]; note?: string }

/** Paste datasheet text; AI turns it into value lines. Lines whose numbers are not in the pasted text are dropped by Python. You confirm before anything is used. */
export function DatasheetAi({ onAdd, onReplace }: { onAdd: (t: string) => void; onReplace: (t: string) => void }) {
  const ai = useAi();
  const [text, setText] = useState("");
  const [res, setRes] = useState<Resp | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function run() {
    setBusy(true); setErr(null);
    try { setRes(await dtsAi<Resp>("values", { text }, true)); }
    catch (e) { setErr(e instanceof Error ? e.message : "The AI request failed."); }
    finally { setBusy(false); }
  }

  return (
    <details style={{ marginTop: 14 }}>
      <summary>Paste datasheet text and let AI write the value lines <span className="ai-tag">AI</span></summary>
      <p className="muted small" style={{ margin: "8px 0" }}>
        The AI only uses numbers that appear in your text; any line with another number is dropped. You see the result and confirm it before it is used.
      </p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} style={{ width: "100%", boxSizing: "border-box", fontFamily: "monospace", fontSize: 12 }}
        placeholder="Paste a table or paragraph from the datasheet, for example: USB0 core base 0x0A600000, size 0x100000 ..." />
      <div className="btn-row">
        <button className="btn" onClick={run} disabled={busy || !text.trim() || !ai.on}>{busy ? "Reading…" : "Turn into value lines"}</button>
        {!ai.on && <span className="muted small">Switch "Use AI" on (top right) to use this.</span>}
      </div>
      {err && <div className="error-banner">{err}</div>}
      {res && res.status !== "ok" && <p className="muted">{res.note || "The AI gave no result."}</p>}
      {res && res.status === "ok" && (
        <div style={{ marginTop: 8 }}>
          <div className="code-wrap"><pre className="dts-preview">{res.spec || "(nothing usable)"}</pre></div>
          {res.note && <p className="muted small">{res.note}</p>}
          {res.dropped.length > 0 && <p className="muted small">Dropped: {res.dropped.join("; ")}</p>}
          {res.problems.map((p, i) => <div key={i} className="validation-item warning"><span className="rule">{p.level}</span><span>{p.message}</span></div>)}
          <div className="btn-row">
            <button className="btn btn-primary" disabled={!res.spec} onClick={() => onAdd(res.spec)}>Add to my values</button>
            <button className="btn" disabled={!res.spec} onClick={() => onReplace(res.spec)}>Replace my values</button>
          </div>
        </div>
      )}
    </details>
  );
}
