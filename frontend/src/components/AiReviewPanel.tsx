import { useState } from "react";
import { aiReviewRun, downloadTextAsFile } from "../api/client";
import type { ReviewResult } from "../api/client";
import { useAi } from "./AiContext";
import { TrustBadge, trustOf } from "./Trust";

interface Props { workbookId: string; project: string }

const KINDS: [string, string][] = [["usb", "USB"], ["eth", "Ethernet"], ["spi", "SPI"], ["uart", "UART"], ["i2c", "I2C"], ["gpio", "GPIO control"], ["display", "Display"]];

// AI review: Python's file stays as it is. The AI works on a COPY and proposes line edits; Python accepts or refuses each edit.
// You get both files, plus every change with its reason.
export function AiReviewPanel({ workbookId, project }: Props) {
  const { on: aiOn } = useAi();
  const [kind, setKind] = useState("spi");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [res, setRes] = useState<ReviewResult | null>(null);

  async function run() {
    setBusy(true); setError(null); setRes(null);
    try { setRes(await aiReviewRun(workbookId, project, kind, note, aiOn)); }
    catch (e) { setError(e instanceof Error ? e.message : "Failed."); }
    finally { setBusy(false); }
  }

  return (
    <div className="panel">
      <p className="muted" style={{ marginTop: 0, maxWidth: "64ch" }}>
        Python generates the file and it stays as it is. The AI reads a copy next to the workbook rows and proposes small line edits. Python accepts an edit only if its line exists once, the braces stay balanced, and every pin it uses is a pin the workbook names. You get both files and the reason for each change.
      </p>
      {error && <div className="error-banner">{error}</div>}
      <div className="form-grid" style={{ margin: "14px 0" }}>
        <label className="field"><span className="field-label">Review the output of</span>
          <select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k[0]} value={k[0]}>{k[1]}</option>)}</select>
        </label>
      </div>
      <label className="field"><span className="field-label">Note for the AI (optional)</span>
        <textarea style={{ width: "100%", minHeight: 64 }} value={note} onChange={(e) => setNote(e.target.value)} placeholder="e.g. the flash pins look wrong; check drive strength" aria-label="Note for the AI" />
      </label>
      <div className="btn-row" style={{ marginTop: 12 }}>
        <button className="btn btn-primary" onClick={run} disabled={busy || !aiOn} title={aiOn ? "" : "Switch on Use AI (top right)"}>{busy ? "Reviewing…" : "Review with AI"}</button>
      </div>
      {!aiOn && <p className="muted small">Needs Use AI (top right).</p>}

      {res && res.files.length === 0 && (
        <div className="status review" style={{ marginTop: 20 }}><h3>{res.status === "unavailable" ? "AI review not available" : "Nothing to review"}</h3>{res.notes.map((n, i) => <p key={i}>{n}</p>)}</div>
      )}
      {res?.files.map((f) => (
        <div key={f.name} className={`status ${f.accepted ? "review" : "complete"}`} style={{ marginTop: 20 }}>
          <h3>{f.name}</h3>
          <p>
            <TrustBadge trust={trustOf([{ text: f.python }])} /> Python file, unchanged{" "}
            {f.ai_copy ? <span className="trust trust-ai">AI-corrected copy · {f.accepted} edit(s)</span> : <span className="trust trust-nothing">No corrections accepted</span>}
          </p>
          {f.edits.length > 0 && (
            <table className="data-table" style={{ marginTop: 10 }}>
              <thead><tr><th /><th>Edit</th><th>Why</th></tr></thead>
              <tbody>
                {f.edits.map((e, i) => (
                  <tr key={i}>
                    <td>{e.accepted ? "✓" : "✗"}</td>
                    <td className="small"><code>{e.op}</code> {e.old && <code>{e.old.trim().slice(0, 80)}</code>}{e.new && <><br />→ <code>{e.new.trim().split("\n")[0].slice(0, 80)}</code></>}</td>
                    <td className="small">{e.accepted ? e.reason : <span className="muted">Refused by Python: {e.why}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {f.diff && <details open style={{ marginTop: 10 }}><summary>Python file vs AI copy</summary><pre className="dts-preview">{f.diff}</pre></details>}
          <div className="btn-row" style={{ marginTop: 12 }}>
            <button className="btn" onClick={() => downloadTextAsFile(f.name, f.python)}>Download Python file</button>
            {f.ai_copy && <button className="btn" onClick={() => downloadTextAsFile(f.name.replace(/(\.[^.]+)?$/, ".ai_corrected$1"), f.ai_copy!)}>Download AI copy</button>}
          </div>
        </div>
      ))}
      {res?.status === "ok" && res.notes.length > 0 && <p className="muted small" style={{ marginTop: 12 }}>{res.notes.join(" · ")}</p>}
    </div>
  );
}
