import type { ReviewEvidence } from "../api/client";

const MARK = { ok: ["✓", "edit-ok"], problem: ["✗", "edit-no"], unclear: ["–", "muted"] } as const;

// What was checked: Python's own counts and format checks, then the AI's checklist (labelled as the AI's opinion),
// then the exact data the AI received (markdown) so a person can check the AI had the evidence.
export function EvidencePanel({ ev }: { ev: ReviewEvidence }) {
  const f = ev.facts;
  return (
    <div className="evidence">
      <h4>What was checked <span className="who py">Python facts</span></h4>
      <div className="facts">
        {([["workbook rows sent", f.rows], ["nodes", f.nodes], ["pins in the file", f.pins], ["related rows left out", f.left]] as const).map(([l, n]) => (
          <div className="fact" key={l}><b>{n}</b><span>{l}</span></div>
        ))}
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead><tr><th /><th>Python's format check</th><th>Result</th></tr></thead>
          <tbody>
            {ev.checks.map((c, i) => (
              <tr key={i}>
                <td className={c.ok === null ? "muted" : c.ok ? "edit-ok" : "edit-no"}>{c.ok === null ? "–" : c.ok ? "✓" : "✗"}</td>
                <td className="small">{c.label}</td><td className="small">{c.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h4>The AI's own report <span className="who ai">AI opinion</span></h4>
      {ev.ai_checklist.length === 0
        ? <p className="muted small">The AI returned no checklist. Rely on the Python facts above.</p>
        : (
          <div className="table-scroll">
            <table className="data-table">
              <thead><tr><th /><th>The AI's checklist</th><th>What it says</th></tr></thead>
              <tbody>
                {ev.ai_checklist.map((c, i) => (
                  <tr key={i}><td className={c.disputed ? "muted" : MARK[c.result][1]} title={c.disputed ? "The AI said no; Python checked and found no problem" : undefined}>{c.disputed ? "≠" : MARK[c.result][0]}</td><td className="small">{c.check}</td><td className="small">{c.disputed ? <span className="muted">AI said: {c.detail}</span> : c.detail}{c.disputed && <div className="disputed">Overruled by Python: it checked this and found no problem. {c.disputed}</div>}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      <p className="muted small">The checklist is the AI's claim. The counts and format checks are done by Python.</p>
      <details><summary>What the AI received: workbook rows (markdown)</summary><pre className="dts-preview md-view">{ev.data_md}</pre></details>
      <details><summary>What the AI received: review guide (markdown)</summary><pre className="dts-preview md-view">{ev.guide_md}</pre>
        <p className="muted small">The guide is a file on the server: <code>backend/app/review_guides/default.md</code>. A file named after the peripheral (for example <code>spi.md</code>) is used for that tab instead.</p></details>
    </div>
  );
}
