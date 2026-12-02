import { ResultViews } from "./ResultViews";
import { TrustBadge, trustOf } from "./Trust";
import { useAi, AiNote } from "./AiContext";
import { useState } from "react";
import { gpioToolRun, downloadTextAsFile } from "../api/client";
import type { GpioToolResponse } from "../types";

interface Props {
  workbookId: string;
  project: string;
}

const split = (s: string) => s.split(/[\s,]+/).filter(Boolean);

export function GpioToolPanel({ workbookId, project }: Props) {
  const [kernel, setKernel] = useState("");
  const [includeText, setIncludeText] = useState("");
  const [excludeText, setExcludeText] = useState("");
  const { on: aiOn } = useAi();
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<GpioToolResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("report");

  async function run() {
    setRunning(true);
    setError(null);
    try {
      const r = await gpioToolRun(workbookId, { project, includePins: split(includeText), excludePins: split(excludeText), aiRoles: aiOn, kernel });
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
      <p className="muted" style={{ marginTop: 0, maxWidth: "64ch" }}>Reset, interrupt, enable and status lines: pins whose selected function is plain GPIO. Python writes the file and re-checks it against the workbook. Roles come from the signal names; the consumer lines are hints in comments only.</p>
      <div className="form-grid" style={{ margin: "14px 0" }}>
        <label className="field"><span>Linux kernel version</span><input value={kernel} onChange={(e) => setKernel(e.target.value)} placeholder="e.g. 6.6" /></label>
        <label className="field"><span>Add pins (GPIO_N)</span><span className="help">e.g. a USB line you want here too</span><input value={includeText} onChange={(e) => setIncludeText(e.target.value)} placeholder="GPIO_38, GPIO_81" /></label>
        <label className="field"><span>Leave out pins</span><input value={excludeText} onChange={(e) => setExcludeText(e.target.value)} placeholder="GPIO_13" /></label>
      </div>
      <AiNote what="a corrected copy of the Python file appears next to it (the Python file is never edited), and an AI draft only if nothing is found but related rows exist." />
      <div className="btn-row" style={{ marginTop: 20 }}>
        <button className="btn btn-primary" onClick={run} disabled={running}>{running ? "Generating and checking…" : "Generate GPIO control files"}</button>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {result && ov && (
        <div style={{ marginTop: 36 }} aria-live="polite">
          <div className={`status ${tone}`}>
            <h3>{ov.headline}</h3>
            <p><TrustBadge trust={trustOf(result.files)} /></p>
            <p>{ov.pin_states} pin state{ov.pin_states === 1 ? "" : "s"}; {ov.left_out} left out. Roles: {Object.entries(ov.roles).filter(([, n]) => n).map(([k, n]) => `${k} ${n}`).join(", ") || "none"}.</p>
            {result.verification && <p className="muted small">Independent check: {result.verification.ok} confirmed, {result.verification.wrong.length} wrong, {result.verification.ambiguous.length} ambiguous.</p>}
            {result.ai_roles && <p className="muted small">AI: {result.ai_roles.status} - {result.ai_roles.note}</p>}
          </div>
          {result.validation_problems.length > 0 && <div className="error-banner"><ul>{result.validation_problems.map((p, i) => <li key={i}>{p}</li>)}</ul></div>}
                    <ResultViews workbookId={workbookId} project={project} kind="gpio" files={result.files}>
<div className="code-wrap" style={{ marginTop: 16 }}>
            <div className="tabs small" role="tablist" aria-label="Output">
              {result.files.map((f) => (
                <button key={f.name} role="tab" aria-selected={tab === f.name} className={`tab ${tab === f.name ? "active" : ""}`} onClick={() => setTab(f.name)}>{f.name}</button>
              ))}
              <button role="tab" aria-selected={tab === "report"} className={`tab ${tab === "report" ? "active" : ""}`} onClick={() => setTab("report")}>Report</button>
              <span className="spacer" />
              <span className="tab-actions">
                <button className="btn btn-small" onClick={() => downloadTextAsFile(tab === "report" ? `${project}_gpio_report.md` : tab, body)}>Download</button>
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
