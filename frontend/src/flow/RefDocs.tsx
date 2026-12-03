import { useState } from "react";
import { refAiTest, refForget, refIngest, refRead } from "../api/client";
import type { RefAiTest, RefRead } from "../api/client";
import { useAi } from "../components/AiContext";
import { chipMismatch, docSets, inSet } from "../lib/chips";
import type { FlowCtx } from "./types";

const COMPONENT = "USB";

/** One slot per component: add its reference documents, read the values with page and quote. Python reads the tables; AI only searches when a table does not hold the value, and every quote is checked. */
export function RefDocs({ c }: { c: FlowCtx }) {
  const ai = useAi();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [res, setRes] = useState<RefRead | null>(null);
  const [test, setTest] = useState<RefAiTest | null>(null);
  const all = c.refDocs.filter((d) => d.component === COMPONENT);
  // documents are read one chip at a time, so values of two different chips are never mixed
  const sets = docSets(all);
  const [pick, setPick] = useState("");
  const active = sets.find((x) => x.toLowerCase() === pick.toLowerCase()) ?? sets[0] ?? "";
  const docs = sets.length > 1 ? all.filter((d) => inSet(d, active)) : all;
  const files = c.tree?.reached ?? [];
  const mismatch = sets.length ? chipMismatch(active, files) : null;

  function rename(id: string, set: string) {
    c.setRefDocs(c.refDocs.map((d) => (d.doc_id === id ? { ...d, set } : d)));
    setRes(null);
  }

  async function add(files: FileList | null) {
    if (!files || files.length === 0) return;
    setBusy(true); setErr(null);
    try {
      const r = await refIngest(COMPONENT, Array.from(files));
      const have = new Set(docs.map((d) => d.doc_id));
      c.setRefDocs([...c.refDocs, ...r.docs.filter((d) => !have.has(d.doc_id))]);
      setRes(null);
    } catch (e) { setErr(e instanceof Error ? e.message : "Adding the file failed."); }
    finally { setBusy(false); }
  }

  async function remove(id: string) {
    await refForget([id]).catch(() => undefined);
    c.setRefDocs(c.refDocs.filter((d) => d.doc_id !== id));
    setRes(null);
  }

  async function read() {
    setBusy(true); setErr(null);
    try { const r = await refRead(COMPONENT, docs.map((d) => d.doc_id), ai.on); setRes(r); c.setRefNotes(r.notes); }
    catch (e) { setErr(e instanceof Error ? e.message : "Reading the documents failed."); }
    finally { setBusy(false); }
  }

  async function runTest() {
    setBusy(true); setErr(null); setTest(null);
    try { setTest(await refAiTest(COMPONENT, docs.map((d) => d.doc_id))); }
    catch (e) { setErr(e instanceof Error ? e.message : "The test failed."); }
    finally { setBusy(false); }
  }

  function use(replace: boolean) {
    if (!res) return;
    const ev = Object.fromEntries(res.items.map((i) => [i.id, i]));
    c.setEvidence(replace ? ev : { ...c.evidence, ...ev });
    c.setSpec(replace || !c.spec.trim() ? res.spec : c.spec.replace(/\s+$/, "") + "\n\n" + res.spec);
  }

  const hex = (n: number) => "0x" + n.toString(16);

  return (
    <section className="flow-section">
      <h2 className="panel-title">Reference documents</h2>
      <p className="muted small" style={{ marginTop: 0 }}>
        Add the documents for each component, such as the vendor's USB overview. Each component only reads its own files. They are kept in the server's memory, not saved, and the values you use are
        checked against your base files in the next steps. Changes that come from a document are never applied until you tick them. Interrupts that arrive through the PDC are compared using the PDC offset in the values below.
      </p>
      <div className="cards" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10 }}>
        <div className="flow-box">
          <strong>{COMPONENT}</strong> <span className="muted small">{all.length ? `${all.length} file(s)` : "no files yet"}</span>
          {all.map((d) => (
            <div key={d.doc_id} className="small" style={{ display: "flex", justifyContent: "space-between", gap: 8, padding: "3px 0" }}>
              <span style={{ overflowWrap: "anywhere" }}>{d.name} <span className="muted">({d.pages} pages, {d.tables} interrupt table(s))</span>
                <span style={{ display: "block" }}>
                  <label className="muted small">Chip{" "}
                    <input value={d.set ?? ""} placeholder="e.g. SM8150" size={10} aria-label={`Chip of ${d.name}`} onChange={(e) => rename(d.doc_id, e.target.value)} />
                  </label>
                </span>
              </span>
              <button className="btn btn-small" onClick={() => remove(d.doc_id)} aria-label={`Remove ${d.name}`}>Remove</button>
            </div>
          ))}
          <label className="btn btn-small" style={{ marginTop: 8, display: "inline-block", cursor: "pointer" }}>
            Add {COMPONENT} files
            <input type="file" multiple accept=".pdf,.txt,.md" style={{ display: "none" }} disabled={busy} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          </label>
        </div>
        <div className="flow-box" style={{ borderStyle: "dashed" }}>
          <strong>More components</strong>
          <p className="muted small" style={{ margin: "6px 0 0" }}>UART, SPI, I2C and the rest get their own slot when their checks are added. Until then they use typed values.</p>
        </div>
      </div>

      {sets.length > 1 && (
        <div className="validation-item warning" style={{ alignItems: "center" }}>
          <span className="rule">chips</span>
          <span>
            These documents are for different chips ({sets.join(", ")}). Values are read for one chip at a time, so they are not mixed.{" "}
            <label>Read for{" "}
              <select style={{ width: "auto" }} value={active} onChange={(e) => { setPick(e.target.value); setRes(null); }} aria-label="Chip to read values for">
                {sets.map((x) => <option key={x} value={x}>{x}</option>)}
              </select>
            </label>
          </span>
        </div>
      )}
      {mismatch && <div className="validation-item warning"><span className="rule">check</span><span>{mismatch}</span></div>}
      {!mismatch && sets.length > 0 && files.length === 0 && <p className="muted small">The chip is a guess from the file name and first pages; change it if it is wrong. Once the base files are chosen, it is compared with their names.</p>}

      <div className="btn-row">
        <button className="btn btn-primary" disabled={busy || docs.length === 0} onClick={read}>{busy ? "Reading…" : "Read values from these documents"}</button>
        <button className="btn" disabled={busy || docs.length === 0 || !ai.on} onClick={runTest}>Test the AI on these documents</button>
        <span className="muted small">{ai.on ? "AI is on: it only searches when a table does not hold a value." : "AI is off: only tables are read."}</span>
      </div>
      {test && (
        <div className="flow-box" style={{ marginTop: 10 }}>
          <strong>AI test</strong> <span className="muted small">Python's exact table reading is the answer key; the AI is not shown it.</span>
          {!test.ok && <p style={{ margin: "6px 0 0" }}>{test.note}</p>}
          {test.ok && test.score && (
            <>
              <table className="data-table" style={{ fontSize: 13, marginTop: 8 }}>
                <tbody>
                  <tr><td>Table rows found</td><td>{test.score.rows_found}</td></tr>
                  <tr><td>Extra facts on table pages (not in Python's rows)</td><td>{test.score.extra_on_table_pages}</td></tr>
                  <tr><td>Invented on pages with no table</td><td>{test.score.invented_on_quiet_pages}</td></tr>
                  <tr><td>Answers Python threw away (quote or number not on the page)</td><td>{test.score.dropped_by_python}</td></tr>
                  <tr><td>Base addresses right (via search)</td><td>{test.score.addresses_right}</td></tr>
                  <tr><td>AI calls, time</td><td>{test.calls} calls, {test.seconds} s</td></tr>
                </tbody>
              </table>
              <details style={{ marginTop: 6 }}>
                <summary>Details</summary>
                {test.tables?.map((t, k) => <div key={k} className="small" style={{ padding: "3px 0" }}>{t.doc}, page {t.page}: found {t.found} of {t.key}{t.missed.length > 0 && <>; missed {t.missed.join(", ")}</>}{t.extra.length > 0 && <>; extra {t.extra.join(", ")}</>}</div>)}
                {test.quiet?.map((t, k) => <div key={k} className="small" style={{ padding: "3px 0" }}>{t.doc}, page {t.page} (no table): {t.invented.length ? `listed ${t.invented.join(", ")}` : "listed nothing, as it should"}</div>)}
                {test.address?.map((a, k) => <div key={k} className="small" style={{ padding: "3px 0" }}>{a.controller} base address: key {a.key}, AI {a.ai ?? "not found"} ({a.right ? "right" : a.result})</div>)}
              </details>
            </>
          )}
        </div>
      )}
      {err && <div className="error-banner">{err}</div>}

      {res && (
        <div style={{ marginTop: 10 }}>
          {res.items.length === 0 && <p className="muted">No values were found in these documents.</p>}
          {res.items.length > 0 && (
            <div style={{ overflowX: "auto" }}>
              <table className="data-table" style={{ width: "100%", fontSize: 13 }}>
                <thead><tr><th>Item</th><th>Value</th><th>Where it came from</th><th>How</th></tr></thead>
                <tbody>
                  {res.items.map((i) => (
                    <tr key={i.id}>
                      <td>{i.controller} {i.key}</td>
                      <td>{i.kind === "loc" ? hex(i.value) : i.value}</td>
                      <td style={{ overflowWrap: "anywhere" }}>
                        {i.doc}, page {i.page}
                        <div className="muted small" style={{ fontFamily: "monospace" }}>{i.quote}</div>
                        {i.note && <div className="muted small">{i.note}</div>}
                        {i.conflict && <div className="validation-item warning"><span className="rule">differs</span><span>{i.conflict}</span></div>}
                      </td>
                      <td>{i.source === "ai" ? <>AI, quote checked</> : "Table"}{i.review && <div className="muted small">needs a look</div>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {res.notes.map((n, k) => <div key={k} className="validation-item warning"><span className="rule">note</span><span>{n}</span></div>)}
          {res.searched.length > 0 && (
            <details style={{ marginTop: 8 }}>
              <summary>What was searched ({res.searched.length})</summary>
              {res.searched.map((s, k) => (
                <div key={k} className="small" style={{ padding: "6px 0" }}>
                  <strong>{s.question}</strong> <span className="muted">{s.result}</span>
                  {s.queries.length > 0 && <div className="muted">Also searched for: {s.queries.join("; ")}</div>}
                  {s.pages.length > 0 && <div className="muted">Passages shown: {s.pages.join(", ")}</div>}
                </div>
              ))}
            </details>
          )}
          <div className="btn-row">
            <button className="btn btn-primary" disabled={!res.spec} onClick={() => use(true)}>Use these values</button>
            <button className="btn" disabled={!res.spec} onClick={() => use(false)}>Add to my values</button>
          </div>
        </div>
      )}
    </section>
  );
}
