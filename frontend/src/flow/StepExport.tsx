import { useState } from "react";
import { dtsAi, downloadTextAsFile } from "../api/client";
import { useAi } from "../components/AiContext";
import type { FlowCtx } from "./types";

interface Review { status: string; concerns: { file: string; quote: string; concern: string }[]; note?: string }

export function StepExport({ c }: { c: FlowCtx }) {
  const ai = useAi();
  const res = c.res;
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);

  function downloadZip() {
    if (!res?.zip_b64) return;
    const bin = atob(res.zip_b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const url = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
    const a = document.createElement("a");
    a.href = url; a.download = "base_dts_fixed.zip"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  async function runReview() {
    if (!res?.diffs) return;
    setBusy(true);
    try { setReview(await dtsAi<Review>("review", { diffs: res.diffs, items: res.items.map((i) => ({ label: i.label, status: i.status })) }, true)); }
    catch { setReview({ status: "error", concerns: [], note: "The review could not run." }); }
    finally { setBusy(false); }
  }

  if (!res?.ok) {
    return (
      <div className="panel">
        <h1 className="page-title">Export</h1>
        <p className="muted">Run the check first. The fixed files and the report appear here.</p>
        <button className="btn" onClick={() => c.go(3)}>Go to Check and fix</button>
      </div>
    );
  }
  const changed = res.files.filter((f) => f.changed);
  const waiting = res.items.some((i) => i.status === "missing" && i.detail.startsWith("not found"));

  return (
    <div className="panel">
      <h1 className="page-title">Export</h1>
      {c.summary && <p>{c.summary.text || c.summary.python} {c.summary.text && <span className="ai-tag">AI</span>}</p>}
      {waiting && <div className="validation-item warning"><span className="rule">open</span><span>Some missing items still wait for your choice in step 4. They are not in these files yet.</span></div>}
      {!res.verify?.ok && !waiting && <div className="validation-item warning"><span className="rule">not verified</span><span>The result did not pass the re-check. See step 4.</span></div>}

      <h2 className="panel-title" style={{ marginTop: 16 }}>Changed files</h2>
      {changed.length === 0 ? <p className="muted">Nothing needed changing.</p> : (
        <>
          {changed.map((f) => (
            <div key={f.path} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, padding: "3px 0" }}>
              <span style={{ flex: 1, overflowWrap: "anywhere" }}>{f.path}</span>
              <button className="btn btn-small" onClick={() => downloadTextAsFile(f.path.split("/").pop() || "file.dtsi", f.text)}>Download</button>
            </div>
          ))}
          <div className="btn-row"><button className="btn btn-primary" onClick={downloadZip}>Download all as zip (same folder layout, with report)</button></div>
        </>
      )}
      <div className="btn-row"><button className="btn" onClick={() => downloadTextAsFile("base_dts_check_report.md", res.report_text, "text/markdown")}>Download report</button></div>
      <p className="muted small">Your uploaded files were never edited. Everything here is a copy.</p>

      {res.diffs && Object.keys(res.diffs).length > 0 && (
        <>
          <h2 className="panel-title" style={{ marginTop: 16 }}>What changed</h2>
          {Object.entries(res.diffs).map(([f, d]) => (
            <details key={f} style={{ marginBottom: 6 }}>
              <summary style={{ overflowWrap: "anywhere" }}>{f}</summary>
              <div className="code-wrap"><pre className="dts-preview">{d}</pre></div>
            </details>
          ))}
          <div className="btn-row">
            <button className="btn" onClick={runReview} disabled={busy || !ai.on}>{busy ? "Reviewing…" : "Review the changes"} <span className="ai-tag">AI</span></button>
            {!ai.on && <span className="muted small">Switch "Use AI" on (top right) to use this.</span>}
          </div>
          {review && review.status === "ok" && (
            review.concerns.length === 0
              ? <p className="muted">The AI found nothing unexpected in the changes.{review.note ? ` ${review.note}` : ""}</p>
              : review.concerns.map((r, i) => (
                <div key={i} className="validation-item warning"><span className="rule">review</span><span>{r.concern} <code>{r.quote}</code> ({r.file})</span></div>
              ))
          )}
          {review && review.status !== "ok" && <p className="muted">{review.note || "No review."}</p>}
        </>
      )}
    </div>
  );
}
