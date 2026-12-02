import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { aiReviewRun, downloadTextAsFile } from "../api/client";
import type { ReviewResult } from "../api/client";
import { useAi } from "./AiContext";
import { trustOf } from "./Trust";
import { EvidencePanel } from "./ReviewEvidence";

interface F { name: string; role?: string; text?: string }
interface Props { workbookId: string; project: string; kind: string; files: F[]; children: ReactNode }

type View = "py" | "ai" | "changes";

// Wraps a tab's "Your files" block. With Use AI off it shows exactly what the tab showed before.
// With Use AI on, three views appear: Python DTS (unchanged), AI-corrected DTS (a copy, only edits Python accepted) and Changes.
// Python's file is never modified. The AI copy is never merged into Combined.
export function ResultViews({ workbookId, project, kind, files, children }: Props) {
  const { on } = useAi();
  const [view, setView] = useState<View>("py");
  const [res, setRes] = useState<ReviewResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pick, setPick] = useState(0);

  const trust = trustOf(files);
  const reviewable = on && trust !== "nothing" && trust !== "ai";
  const sig = files.map((f) => f.name + ":" + (f.text ?? "").length).join("|");

  useEffect(() => {
    setRes(null); setError(null); setPick(0);
    if (!reviewable) return;
    let dead = false;
    setBusy(true);
    const py: Record<string, string> = {};
    files.filter((f) => f.role !== "ai_draft").forEach((f) => { if (f.text) py[f.name] = f.text; });
    aiReviewRun(workbookId, project, kind, "", true, py)
      .then((r) => { if (!dead) setRes(r); })
      .catch((e) => { if (!dead) setError(e instanceof Error ? e.message : "AI review failed."); })
      .finally(() => { if (!dead) setBusy(false); });
    return () => { dead = true; };
  }, [sig, reviewable]); // eslint-disable-line

  if (!on || trust === "nothing") return <>{children}</>;
  if (trust === "ai") {
    return (
      <>
        <p className="muted small view-note">Python found nothing here, so this is the AI draft: written by the AI from the raw rows, then audited by Python. There is no Python file to correct.</p>
        {children}
      </>
    );
  }

  const files2 = res?.files ?? [];
  const total = files2.reduce((n, f) => n + f.accepted, 0);
  const edits = files2.flatMap((f) => f.edits.map((e) => ({ ...e, file: f.name })));
  const cur = files2[Math.min(pick, Math.max(0, files2.length - 1))];

  const bar = (
    <div className="tabs small view-bar" role="tablist" aria-label="Python or AI-corrected">
      <button role="tab" aria-selected={view === "py"} className={`tab ${view === "py" ? "active" : ""}`} onClick={() => setView("py")}>Python DTS</button>
      <button role="tab" aria-selected={view === "ai"} className={`tab ${view === "ai" ? "active" : ""}`} onClick={() => setView("ai")}>
        AI-corrected DTS {busy ? <span className="muted small">checking…</span> : res?.status === "ok" ? <span className="count">{total}</span> : null}
      </button>
      <button role="tab" aria-selected={view === "changes"} className={`tab ${view === "changes" ? "active" : ""}`} onClick={() => setView("changes")}>
        Changes {edits.length > 0 && <span className="count">{edits.length}</span>}
      </button>
    </div>
  );

  let body: ReactNode = null;
  if (view === "py") body = <><p className="muted small view-note">Python file. Never changed by the AI. This is the reference.</p>{children}</>;
  if (view !== "py" && busy) body = <p className="muted view-note">The AI is comparing this file with the workbook rows…</p>;
  else if (view !== "py" && error) body = <div className="error-banner">{error}</div>;
  else if (view !== "py" && res && res.status !== "ok") body = <p className="muted view-note">{res.notes.join(" ")}</p>;
  else if (view === "ai" && res) {
    const flagged = (cur?.evidence?.ai_checklist ?? []).filter((c) => c.result === "problem");
    const real = flagged.filter((c) => !c.disputed).length;
    const notReviewed = files2.filter((f) => f.state && f.state !== "reviewed");
    body = cur?.state && cur.state !== "reviewed"
      ? <div className="empty-view"><b>Not reviewed by the AI</b><span>{cur.why}. This is not a "no corrections needed": nothing was checked by the AI for this file. The Python facts below still apply.</span></div>
      : !cur?.ai_copy
      ? flagged.length === 0
        ? <div className="empty-view"><b>No corrections needed</b><span>The AI compared this file with the workbook rows and found nothing to change. The Python file stands as it is.{notReviewed.length ? ` Note: ${notReviewed.map((f) => f.name).join(", ")} could not be reviewed (see that file's tab).` : ""}</span></div>
        : <div className="empty-view"><b>The AI raised {flagged.length} concern(s); no edit was applied</b><span>{real === 0 ? "Python checked each against the rows and disputes all of them: the Python file stands as it is." : `${real} could not be disputed by Python: look at them in the checklist below. The Python file is unchanged.`} See Changes for edits Python refused.</span></div>
      : (
        <div className="code-wrap">
          <p className="view-banner">AI-CORRECTED COPY. The Python file is unchanged and is the reference. {cur.accepted} edit(s) proposed by the AI and accepted by Python's checks. Review every line before use. Not part of Combined.</p>
          <div className="tabs small" role="tablist" aria-label="Files">
            {files2.map((f, i) => <button key={f.name} role="tab" aria-selected={cur === f} className={`tab ${cur === f ? "active" : ""}`} onClick={() => setPick(i)}>{f.name}{f.accepted ? <span className="count">{f.accepted}</span> : null}</button>)}
            <span className="spacer" />
            <span className="tab-actions">
              <button className="btn btn-small" onClick={() => downloadTextAsFile(cur.name.replace(/(\.[^.]+)?$/, ".ai_corrected$1"), cur.ai_copy!)}>Download AI copy</button>
            </span>
          </div>
          <pre className="dts-preview">{cur.marked.map(([m, l], i) => <span key={i} className={`dl ${m === "+" ? "add" : m === "-" ? "del" : ""}`}>{m === " " ? "  " : m + " "}{l}{"\n"}</span>)}</pre>
          <p className="muted small view-note">Red lines are Python's, green lines are the AI's. Everything else is identical to the Python file.</p>
        </div>
      );
    body = <>{body}{cur?.evidence && <EvidencePanel ev={cur.evidence} />}</>;
    if (!cur?.ai_copy && files2.length > 1) {
      body = <>
        <div className="tabs small" role="tablist" aria-label="Files">
          {files2.map((f, i) => <button key={f.name} role="tab" aria-selected={cur === f} className={`tab ${cur === f ? "active" : ""}`} onClick={() => setPick(i)}>{f.name}{f.state && f.state !== "reviewed" ? <span className="count">!</span> : null}</button>)}
        </div>
        {body}
      </>;
    }
  } else if (view === "changes" && res) {
    body = edits.length === 0
      ? <div className="empty-view"><b>No edits proposed</b><span>Nothing in the workbook rows contradicts the Python file.</span></div>
      : (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th /><th>Edit</th><th>Why</th></tr></thead>
            <tbody>
              {edits.map((e, i) => (
                <tr key={i}>
                  <td className={e.accepted ? "edit-ok" : "edit-no"}>{e.accepted ? "✓" : "✗"}</td>
                  <td className="small"><code>{e.op}</code> {e.old && <code>{e.old.trim().slice(0, 90)}</code>}{e.new && <><br />→ <code>{e.new.trim().split("\n")[0].slice(0, 90)}</code></>}{files2.length > 1 && <div className="muted small">{e.file}</div>}</td>
                  <td className="small">{e.accepted ? e.reason : <span className="muted">Refused by Python: {e.why}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
  }

  return (
    <div className="result-views">
      {bar}
      {body}
      <p className="muted small view-note">The AI only reads the Python file and the workbook rows. Python accepts an edit only if its line exists once, the braces stay balanced, every pin it uses is named by the workbook, and it names no project. <b>Python DTS</b> is the reference, <b>AI-corrected DTS</b> is a copy, <b>Changes</b> lists each edit with the AI's reason.</p>
    </div>
  );
}
