import { ResultViews } from "./ResultViews";
import { TrustBadge, trustOf } from "./Trust";
import { useState } from "react";
import { displayToolRun, downloadTextAsFile } from "../api/client";
import { useAi, AiNote } from "./AiContext";
import type { DisplayToolResponse } from "../types";

interface Props {
  workbookId: string;
  project: string;
}

export function DisplayToolPanel({ workbookId, project }: Props) {
  const { on: aiOn } = useAi();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<DisplayToolResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("report");

  async function run() {
    setRunning(true);
    setError(null);
    try {
      const r = await displayToolRun(workbookId, { project, aiCheck: aiOn });
      setResult(r);
      setTab(r.files.length ? r.files[0].name : "report");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Run failed.");
    } finally {
      setRunning(false);
    }
  }

  const ov = result?.overview;
  const tone = !ov ? "" : ov.status === "complete" ? "complete" : ov.status === "problems" ? "problems" : "review";
  const body = !result ? "" : tab === "report" ? result.report_text : (result.files.find((f) => f.name === tab)?.text ?? "");

  return (
    <div className="panel">
      <p className="muted" style={{ marginTop: 0, maxWidth: "64ch" }}>Display control pins (backlight, panel reset, interrupt, detect, enable). Which names count as display pins comes from the Workbook settings tab, never from a project name. LVDS / DSI / DP pads are listed, not written. Panel timings, lanes and panel nodes are not in a PinMux workbook.</p>
      <AiNote what="a corrected copy of the Python file appears next to it (the Python file is never edited), and an AI draft only if nothing is found but related rows exist." />
      <div className="btn-row" style={{ marginTop: 20 }}>
        <button className="btn btn-primary" onClick={() => run()} disabled={running}>{running ? "Generating and checking…" : "Generate display files"}</button>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {result && ov && (
        <div style={{ marginTop: 36 }} aria-live="polite">
          <div className={`status ${tone}`}>
            <h3>{ov.headline}</h3>
            <p><TrustBadge trust={trustOf(result.files)} /></p>
            <p>{ov.pin_states} control pin{ov.pin_states === 1 ? "" : "s"}; {ov.dedicated} dedicated pad{ov.dedicated === 1 ? "" : "s"} (not pinctrl); {ov.elsewhere} written by another tab. Profile: {ov.profile}{ov.profile_confirmed ? "" : " (not confirmed)"}.</p>
            {result.verification && <p className="muted small">Independent check: {result.verification.ok} confirmed, {result.verification.wrong.length} wrong, {result.verification.ambiguous.length} ambiguous.</p>}
            {result.ai_ledger.map((l) => <p key={l.label} className="muted small">AI - {l.label}: {l.status} ({l.calls} call{l.calls === 1 ? "" : "s"}, {l.tokens} tokens). {l.effect}</p>)}
          </div>
          {result.validation_problems.length > 0 && <div className="error-banner"><ul>{result.validation_problems.map((p, i) => <li key={i}>{p}</li>)}</ul></div>}
          {result.items.filter((i) => i.kind === "decision").length > 0 && (
            <div className="decisions">
              <h3>Needs your decision ({result.items.filter((i) => i.kind === "decision").length})</h3>
              <ol>{result.items.filter((i) => i.kind === "decision").map((i, k) => <li key={k}>{i.text}</li>)}</ol>
            </div>
          )}
          {result.items.filter((i) => i.kind !== "decision").map((i, k) => <p key={k} className="muted small">{i.text}</p>)}
          {result.pins.length > 0 && (
            <table className="data-table" style={{ marginTop: 16 }}>
              <thead><tr><th>Pin</th><th>Signal</th><th>Role</th><th>Function</th><th>Direction</th><th>Matched by</th><th>Path</th></tr></thead>
              <tbody>{result.pins.map((p) => <tr key={p.pin}><td>{p.pin}</td><td>{p.signal}</td><td>{p.role}</td><td>{p.function}</td><td>{p.direction}</td><td>{p.confidence}</td><td>{p.path}</td></tr>)}</tbody>
            </table>
          )}
          {(result.dedicated.length > 0 || result.elsewhere.length > 0 || result.left_out.length > 0) && (
            <details style={{ marginTop: 16 }}>
              <summary>Not written here <span className="hint">{result.dedicated.length} dedicated pad(s), {result.elsewhere.length} in another tab, {result.left_out.length} left out</span></summary>
              {result.dedicated.length > 0 && <><p className="muted small">Dedicated pads (LVDS / DSI / DP lanes): not pinctrl, no state generated.</p><ul>{result.dedicated.map((d) => <li key={d.pin}>{d.pin}{d.signal ? ` - ${d.signal}` : ""}</li>)}</ul></>}
              {result.elsewhere.length > 0 && <><p className="muted small">Written by another tab:</p><ul>{result.elsewhere.map((d) => <li key={d.pin}>{d.pin} ({d.where}){d.signal ? ` - ${d.signal}` : ""}</li>)}</ul></>}
              {result.left_out.length > 0 && <><p className="muted small">Left out:</p><ul>{result.left_out.map((d) => <li key={d.pin}>{d.pin} - {d.reason}</li>)}</ul></>}
            </details>
          )}
          <ResultViews workbookId={workbookId} project={project} kind="display" files={result.files}>
          <div className="code-wrap" style={{ marginTop: 16 }}>
            <div className="tabs small" role="tablist" aria-label="Output">
              {result.files.map((f) => (
                <button key={f.name} role="tab" aria-selected={tab === f.name} className={`tab ${tab === f.name ? "active" : ""}`} onClick={() => setTab(f.name)}>{f.name}</button>
              ))}
              <button role="tab" aria-selected={tab === "report"} className={`tab ${tab === "report" ? "active" : ""}`} onClick={() => setTab("report")}>Report</button>
              <span className="spacer" />
              <span className="tab-actions">
                <button className="btn btn-small" onClick={() => downloadTextAsFile(tab === "report" ? `${project}_display_report.md` : tab, body)}>Download</button>
              </span>
            </div>
            <pre className="dts-preview">{body}</pre>
          </div>
          </ResultViews>
        </div>
      )}
    </div>
  );
}
