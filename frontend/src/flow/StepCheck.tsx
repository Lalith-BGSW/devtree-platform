import { useState } from "react";
import { dtsAi, qnxCheck } from "../api/client";
import type { QnxCheckItem, QnxCheckResponse } from "../api/client";
import { useAi } from "../components/AiContext";
import { LinkedFilesTree } from "../components/LinkedFilesTree";
import type { AiSummary, Choice, FlowCtx } from "./types";
import { specControllers, specValues } from "../lib/persist";
import { chipMismatch, docSets } from "../lib/chips";

const STATUS: Record<string, { label: string; color: string }> = {
  ok: { label: "OK", color: "var(--accent)" },
  wrong: { label: "Wrong, fixed", color: "var(--warn)" },
  missing: { label: "Not found", color: "var(--warn)" },
  decision: { label: "Your decision", color: "var(--error, #b3261e)" },
  extra: { label: "Extra, left alone", color: "var(--muted)" },
};

const waiting = (i: QnxCheckItem) => i.status === "missing" && !!i.place && i.detail.startsWith("not found");

function slim(r: QnxCheckResponse) {
  return { summary: r.summary, verify: r.verify, items: r.items.map((i) => ({ label: i.label, status: i.status, detail: i.detail })), missing_includes: r.missing_includes };
}

export function StepCheck({ c }: { c: FlowCtx }) {
  const ai = useAi();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [sel, setSel] = useState<string[]>([]);
  const [asking, setAsking] = useState<string | null>(null);
  const [apply, setApply] = useState<string[]>([]);       // changes read from documents that the person ticked

  const format = c.env === "linux" ? "linux" : "qnx";
  const used = c.picked.filter((p) => p.use).map((p) => ({ file: p.file, path: p.path }));
  const ready = !!c.spec.trim() && !!c.base && used.length > 0;

  // everything read from a document is analysed but held back until it is ticked
  // evidence counts only while the value in step 2 is still the document's; a value the person changed is theirs and is applied as before
  const sv = specValues(c.spec);
  const ev = (id: string) => { const e = c.evidence[id]; return e && sv[id.toUpperCase()] === e.value ? e : undefined; };
  const docIds = Object.keys(c.evidence).filter((id) => ev(id));
  const holdFor = (ticked: string[]) => docIds.filter((id) => !ticked.includes(id));

  // what the documents do not settle, shown next to the result
  const conflicts = docIds.filter((id) => ev(id)?.conflict).map((id) => `${id}: ${ev(id)!.conflict}`);
  const usedNames = new Set(docIds.map((id) => ev(id)!.doc));
  const reached = c.tree?.reached ?? [];
  const chipWarns = docSets(c.refDocs.filter((d) => usedNames.has(d.name))).map((x) => chipMismatch(x, reached)).filter((x): x is string => !!x);
  const covered = new Set(specControllers(c.spec).map((x) => (c.aliases[x.name] ?? x.name).toUpperCase()));
  const uncovered = format === "linux" && docIds.length > 0 ? (c.tree?.controllers ?? []).filter((k) => !covered.has(k.label.toUpperCase())) : [];
  const docNotes = docIds.length > 0 ? c.refNotes : [];

  async function run(placement: Record<string, string>, accept: string[], ticked: string[] = apply) {
    setBusy(true); setError(null);
    try {
      const r = await qnxCheck(used, c.spec, c.guest, c.pdc, accept, c.base, format, placement, c.aliases, holdFor(ticked));
      c.setRes(r); c.setPlacement(placement);
      // a default answer for every item that is waiting for a place
      const next: Record<string, Choice> = {};
      r.items.filter(waiting).forEach((i) => {
        next[i.id] = choices[i.id] ?? { mode: i.place!.suggested ? "suggested" : "new", file: i.place!.files[0] ?? "", name: `${(i.label.split(" ")[0] || "added").toLowerCase()}_added.dtsi` };
      });
      setChoices(next);
      if (r.ok) {
        const s = await dtsAi<AiSummary>("summary", { result: slim(r) }, ai.on).catch(() => null);
        c.setSummary(s);
      }
    } catch (e) { setError(e instanceof Error ? e.message : "Check failed."); }
    finally { setBusy(false); }
  }

  function placementFromChoices(): Record<string, string> {
    const out: Record<string, string> = { ...c.placement };
    (c.res?.items ?? []).filter(waiting).forEach((i) => {
      const ch = choices[i.id]; if (!ch) return;
      out[i.id] = ch.mode === "suggested" ? i.place!.suggested : ch.mode === "file" ? ch.file : "NEW:" + (ch.name.trim() || "added.dtsi");
    });
    return out;
  }

  async function askAi(i: QnxCheckItem) {
    setAsking(i.id);
    try {
      const opts = Array.from(new Set([i.place!.suggested, ...i.place!.files].filter(Boolean)));
      const r = await dtsAi<{ file: string; why: string }>("place", { label: i.label, options: opts }, true);
      if (r.file) setChoices({ ...choices, [i.id]: { ...choices[i.id], mode: "file", file: r.file } });
    } catch { /* optional */ } finally { setAsking(null); }
  }

  const res = c.res;
  const pending = res?.items.filter(waiting) ?? [];
  const decisions = res?.items.filter((i) => i.status === "decision") ?? [];
  const held = res?.items.filter((i) => i.held) ?? [];
  // a missing interrupt read from a document cannot be added: the document gives a number, not whether it is a GIC or a PDC interrupt
  const canTick = (i: QnxCheckItem) => !!i.held && !(i.status === "missing" && i.kind === "intr");

  return (
    <div className="panel">
      <h1 className="page-title">Check and fix</h1>
      <p className="lead">Your data is compared with every linked file. Wrong values are fixed in copies; for anything not found, you say where it goes.</p>
      {error && <div className="error-banner">{error}</div>}

      <div className="btn-row" style={{ marginTop: 0 }}>
        <button className="btn btn-primary" onClick={() => run({}, [])} disabled={busy || !ready}>{busy ? "Checking…" : res ? "Check again from scratch" : "Check"}</button>
        {!ready && <span className="muted small">{!c.spec.trim() ? "Add your values in step 2." : "Choose the folder and the base file in step 3."}</span>}
      </div>

      {res && !res.ok && res.data_problems.map((p, i) => <div key={i} className="validation-item"><span className="rule">{p.level}</span><span>{p.message}</span></div>)}

      {res?.ok && (
        <div style={{ marginTop: 16 }} aria-live="polite">
          {c.summary && (
            <div className="flow-box">
              <strong>Summary</strong> {c.summary.text && <span className="ai-tag">AI</span>}
              <p style={{ margin: "6px 0 0" }}>{c.summary.text || c.summary.python}</p>
              {c.summary.status === "dropped" && <p className="muted small">The AI wording was dropped because it used numbers that are not in the result.</p>}
            </div>
          )}

          {(conflicts.length > 0 || chipWarns.length > 0 || docNotes.length > 0 || uncovered.length > 0) && (
            <div className="flow-box" style={{ marginTop: 12 }}>
              <strong>About your documents</strong>
              {chipWarns.map((w, k) => <div key={"c" + k} className="validation-item warning"><span className="rule">check</span><span>{w}</span></div>)}
              {conflicts.map((w, k) => <div key={"d" + k} className="validation-item warning"><span className="rule">differs</span><span>{w}</span></div>)}
              {docNotes.map((w, k) => <div key={"n" + k} className="validation-item"><span className="rule">not in your documents</span><span>{w}</span></div>)}
              {uncovered.length > 0 && (
                <div className="validation-item"><span className="rule">not covered</span>
                  <span>The base files also contain {uncovered.map((k) => k.label).join(", ")}, which your values do not mention, so {uncovered.length > 1 ? "they were" : "it was"} not checked. Add values for {uncovered.length > 1 ? "them" : "it"}, or ignore this if you do not need {uncovered.length > 1 ? "them" : "it"} checked.</span>
                </div>
              )}
            </div>
          )}

          <div style={{ overflowX: "auto", marginTop: 12 }}>
            <table className="data-table" style={{ width: "100%", fontSize: 13 }}>
              <thead><tr><th>Item</th><th>Your data</th><th>In the files</th><th>Result</th><th>File</th><th>Detail</th></tr></thead>
              <tbody>
                {res.items.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {r.label}
                      {ev(r.id) && (
                        <div className="muted small" style={{ overflowWrap: "anywhere" }}>
                          {ev(r.id)!.doc}, page {ev(r.id)!.page}: <span style={{ fontFamily: "monospace" }}>{ev(r.id)!.quote}</span>
                          {ev(r.id)!.review && <> (needs a look{ev(r.id)!.note ? `: ${ev(r.id)!.note}` : ""})</>}
                          {ev(r.id)!.conflict && <div style={{ color: "var(--warn)" }}>The documents disagree: {ev(r.id)!.conflict}</div>}
                        </div>
                      )}
                    </td><td>{r.data}</td><td>{r.base}</td>
                    <td style={{ color: STATUS[r.status].color }}>{r.held ? "Waiting for your OK" : r.status === "missing" && r.detail.startsWith("added") ? "Added" : STATUS[r.status].label}</td>
                    <td style={{ overflowWrap: "anywhere" }}>{r.file}</td>
                    <td style={{ overflowWrap: "anywhere" }}>
                      {r.held ? (
                        canTick(r) ? (
                          <label style={{ display: "flex", gap: 6, alignItems: "flex-start" }}>
                            <input type="checkbox" checked={apply.includes(r.id)} onChange={(e) => setApply(e.target.checked ? [...apply, r.id] : apply.filter((x) => x !== r.id))} />
                            <span>{r.detail.replace("waiting for your OK: ", "")}. Apply the document's value.</span>
                          </label>
                        ) : (
                          <span>The document gives this number but not whether it is a GIC or a PDC interrupt, so it is not added. If it is a PDC pin, write it as "pdc N" in step 2.</span>
                        )
                      ) : r.status === "decision" && format === "qnx" ? (
                        <label style={{ display: "flex", gap: 6, alignItems: "flex-start" }}>
                          <input type="checkbox" checked={sel.includes(r.id)} onChange={(e) => setSel(e.target.checked ? [...sel, r.id] : sel.filter((x) => x !== r.id))} />
                          <span>{r.detail}. Replace it with your value.</span>
                        </label>
                      ) : r.detail}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {pending.length > 0 && (
            <div className="flow-box" style={{ marginTop: 14 }}>
              <strong>Where should the missing items go?</strong>
              <p className="muted small" style={{ margin: "4px 0 8px" }}>
                Suggested: the file that already holds the related items. A new file is created beside the base file and included from it.
              </p>
              {pending.map((i) => {
                const ch = choices[i.id]; if (!ch) return null;
                const set = (p: Partial<Choice>) => setChoices({ ...choices, [i.id]: { ...ch, ...p } });
                return (
                  <div key={i.id} style={{ borderTop: "1px solid var(--line)", padding: "8px 0" }}>
                    <div style={{ fontWeight: 500 }}>{i.label} <span className="muted" style={{ fontWeight: 400 }}>= {i.data}</span></div>
                    {i.place!.suggested && (
                      <label style={{ display: "block", fontSize: 14 }}>
                        <input type="radio" name={`pl-${i.id}`} checked={ch.mode === "suggested"} onChange={() => set({ mode: "suggested" })} /> {i.place!.suggested} (suggested)
                      </label>
                    )}
                    {i.place!.files.length > 1 && (
                      <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 14, flexWrap: "wrap" }}>
                        <input type="radio" name={`pl-${i.id}`} checked={ch.mode === "file"} onChange={() => set({ mode: "file" })} /> A different linked file:
                        <select value={ch.file} onChange={(e) => set({ mode: "file", file: e.target.value })} style={{ maxWidth: "100%" }}>
                          {i.place!.files.map((f) => <option key={f} value={f}>{f}</option>)}
                        </select>
                        {ai.on && <button className="btn btn-small" disabled={asking === i.id} onClick={() => askAi(i)}>{asking === i.id ? "Asking…" : "Ask AI"}</button>}
                      </label>
                    )}
                    {(i.place!.can_new ?? true) && (
                      <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 14, flexWrap: "wrap" }}>
                        <input type="radio" name={`pl-${i.id}`} checked={ch.mode === "new"} onChange={() => set({ mode: "new" })} /> A new file:
                        <input type="text" value={ch.name} onChange={(e) => set({ mode: "new", name: e.target.value })} style={{ width: 220 }} aria-label="New file name" />
                      </label>
                    )}
                  </div>
                );
              })}
              <div className="btn-row">
                <button className="btn btn-primary" disabled={busy} onClick={() => run(placementFromChoices(), sel)}>Apply my choices and check again</button>
              </div>
            </div>
          )}

          {held.some(canTick) && (
            <div className="btn-row">
              <button className="btn btn-primary" disabled={busy || apply.length === 0} onClick={() => run(placementFromChoices(), sel, apply)}>
                Apply the {apply.length} ticked change(s) and check again
              </button>
              <span className="muted small">Changes read from your documents wait here until you tick them. The files are copies; your uploads are never edited.</span>
            </div>
          )}

          {decisions.length > 0 && format === "qnx" && (
            <div className="btn-row">
              <button className="btn" disabled={busy || sel.length === 0} onClick={() => run(placementFromChoices(), sel)}>Apply the {sel.length} ticked decision(s) and check again</button>
            </div>
          )}

          {res.verify && (
            <div className="validation-item" style={{ marginTop: 12, borderLeftColor: res.verify.ok ? "var(--accent)" : "var(--warn)" }}>
              <span className="rule">{res.verify.ok ? "verified" : pending.length ? "waiting" : "not verified"}</span>
              <span>
                {res.verify.ok && held.length > 0 ? `Everything applied was read again and matches. ${held.length} change(s) from your documents are waiting for your OK.`
                  : res.verify.ok ? "The fixed files were read again together: every item matches your data and the files parse cleanly."
                  : pending.length ? "Choose where the missing items go, then check again. Nothing is added until you do."
                  : `Still open: ${[...res.verify.pending, ...res.verify.parse_problems].join("; ")}`}
                {res.verify.duplicates.length > 0 && ` Repeated after merging: ${res.verify.duplicates.join("; ")}.`}
              </span>
            </div>
          )}
          {res.notes?.map((n, i) => <div key={i} className="validation-item warning"><span className="rule">note</span><span>{n}</span></div>)}
          {res.missing_includes?.map((m, i) => (
            <div key={i} className="validation-item error"><span className="rule">file not found</span><span>{m.file} includes "{m.include}", which is not in the uploaded folder.</span></div>
          ))}

          {res.reached && res.edges && (
            <LinkedFilesTree reached={res.reached} edges={res.edges} missing={res.missing_includes ?? []} items={res.items}
              changed={res.files.filter((f) => f.changed).map((f) => f.path)} />
          )}

          <div className="btn-row">
            <button className="btn" onClick={() => c.go(2)}>Back</button>
            <button className="btn btn-primary" onClick={() => c.go(4)}>Next: export</button>
          </div>
        </div>
      )}
    </div>
  );
}
