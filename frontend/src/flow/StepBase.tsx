import { useEffect, useRef, useState } from "react";
import { dtsAi, dtsTree } from "../api/client";
import { useAi } from "../components/AiContext";
import { LinkedFilesTree } from "../components/LinkedFilesTree";
import { specControllers } from "../lib/persist";
import type { FlowCtx, Picked } from "./types";

const WANTED = /\.(dts|dtsi|dtso|txt|cfg|conf)$/i;
const BASEABLE = /\.(dts|dtsi|dtso)$/i;

interface NamesResp { pairs: Record<string, { label: string; why: string; by: string }>; note?: string }
interface GapsResp { nodes: { label: string; name: string; compatible: string; file: string }[]; hints: { label: string; component: string; quote: string }[]; note?: string }

export function StepBase({ c }: { c: FlowCtx }) {
  const ai = useAi();
  const folderRef = useRef<HTMLInputElement>(null);
  const filesRef = useRef<HTMLInputElement>(null);
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [names, setNames] = useState<NamesResp | null>(null);
  const [gaps, setGaps] = useState<GapsResp | null>(null);

  function add(list: FileList | null) {
    if (!list?.length) return;
    const next = [...c.picked];
    for (const f of Array.from(list)) {
      const path = ((f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name).replace(/\\/g, "/");
      if (!WANTED.test(path)) continue;
      const i = next.findIndex((x) => x.path === path);
      if (i >= 0) next[i] = { file: f, path, use: true }; else next.push({ file: f, path, use: true });
    }
    next.sort((a, b) => a.path.localeCompare(b.path));
    c.setPicked(next); c.setTree(null); c.setRes(null);
  }
  const used: Picked[] = c.picked.filter((p) => p.use);
  const options = used.filter((p) => BASEABLE.test(p.path) && (!filter || p.path.toLowerCase().includes(filter.toLowerCase()) || p.path === c.base)).slice(0, 300);
  const baseOk = used.some((p) => p.path === c.base);

  // what the base file reaches: refreshed whenever the files or the base change
  useEffect(() => {
    if (!baseOk) { c.setTree(null); return; }
    let dead = false;
    const t = window.setTimeout(async () => {
      setBusy(true); setErr(null);
      try {
        const tr = await dtsTree(used.map((p) => ({ file: p.file, path: p.path })), c.base);
        if (!dead) c.setTree(tr);
      } catch (e) { if (!dead) { c.setTree(null); setErr(e instanceof Error ? e.message : "Could not read the base file."); } }
      finally { if (!dead) setBusy(false); }
    }, 300);
    return () => { dead = true; window.clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.base, c.picked, baseOk]);

  // names in your data that no controller label matches: address match first (Python), AI for the rest
  useEffect(() => {
    const tr = c.tree;
    if (!tr) { setNames(null); setGaps(null); return; }
    let dead = false;
    const want = specControllers(c.spec);
    const have = new Set(tr.controllers.map((x) => x.label));
    const unmatched = want.filter((w) => !have.has(w.name) && !c.aliases[w.name]);
    (async () => {
      try {
        if (unmatched.length && tr.controllers.length) {
          const r = await dtsAi<NamesResp>("names", { unmatched, candidates: tr.controllers }, ai.on);
          if (!dead) setNames(r);
        } else if (!dead) setNames(null);
        const covered = [...want.map((w) => w.name), ...Object.values(c.aliases)];
        const g = await dtsAi<GapsResp>("gaps", { inventory: tr.inventory, covered }, ai.on);
        if (!dead) setGaps(g);
      } catch { /* hints are optional */ }
    })();
    return () => { dead = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c.tree, c.spec, ai.on]);

  const tags: Record<string, string[]> = {};
  c.tree?.controllers.forEach((x) => { (tags[x.file] ??= []).push(`${x.label} found`); });

  return (
    <div className="panel">
      <h1 className="page-title">Base files</h1>
      <p className="lead">Upload the folder you received. Choose the base file; the check starts there and follows every #include.</p>
      {err && <div className="error-banner">{err}</div>}

      <input ref={folderRef} type="file" style={{ display: "none" }} multiple {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      <input ref={filesRef} type="file" style={{ display: "none" }} multiple accept=".dts,.dtsi,.dtso,.txt,.cfg,.conf"
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      <div className="btn-row" style={{ marginTop: 0 }}>
        <button className="btn btn-primary" onClick={() => folderRef.current?.click()}>Choose folder</button>
        <button className="btn" onClick={() => filesRef.current?.click()}>Add files</button>
        {c.picked.length > 0 && <button className="btn" onClick={() => { c.setPicked([]); c.setTree(null); c.setRes(null); }}>Clear all</button>}
      </div>
      {c.picked.length > 0 && (
        <details style={{ marginTop: 10 }}>
          <summary>{used.length} of {c.picked.length} file(s) will be read. Untick any you do not want.</summary>
          <div style={{ maxHeight: 220, overflow: "auto", border: "1px solid var(--line)", borderRadius: 8, padding: "6px 10px", marginTop: 6 }}>
            {c.picked.map((p, i) => (
              <label key={p.path} style={{ display: "flex", gap: 8, fontSize: 12, alignItems: "center", padding: "2px 0" }}>
                <input type="checkbox" checked={p.use} onChange={(e) => c.setPicked(c.picked.map((x, j) => (j === i ? { ...x, use: e.target.checked } : x)))} />
                <span style={{ overflowWrap: "anywhere" }}>{p.path}</span>
              </label>
            ))}
          </div>
        </details>
      )}

      {c.picked.length > 0 && (
        <div style={{ marginTop: 14 }}>
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>Base file</label>
          <input type="text" placeholder="Type to narrow the list, e.g. sa8195-vm" value={filter} onChange={(e) => setFilter(e.target.value)}
            style={{ display: "block", marginBottom: 6, width: "100%", maxWidth: 360 }} />
          <select value={baseOk ? c.base : ""} onChange={(e) => { c.setBase(e.target.value); c.setRes(null); }} style={{ maxWidth: "100%" }}>
            <option value="">Choose the base file…</option>
            {options.map((p) => <option key={p.path} value={p.path}>{p.path}</option>)}
          </select>
          {options.length === 300 && <p className="muted small">Showing the first 300. Type above to narrow the list.</p>}
        </div>
      )}

      {busy && <p className="muted">Reading the include chain…</p>}
      {c.tree && (
        <>
          <LinkedFilesTree reached={c.tree.reached} edges={c.tree.edges} missing={c.tree.missing_includes} items={[]} changed={[]} tags={tags} />
          {c.tree.missing_includes.length === 0
            ? <div className="validation-item"><span className="rule">includes</span><span>Every included file was found.</span></div>
            : c.tree.missing_includes.map((m, i) => (
              <div key={i} className="validation-item error"><span className="rule">file not found</span><span>{m.file} includes "{m.include}", which is not in the uploaded folder.</span></div>
            ))}

          {names && Object.keys(names.pairs).length > 0 && (
            <div className="flow-box">
              <strong>Names that do not match a controller in the files</strong>
              {Object.entries(names.pairs).map(([nm, p]) => (
                <label key={nm} style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 14, margin: "6px 0" }}>
                  <input type="checkbox" checked={c.aliases[nm] === p.label} onChange={(e) => {
                    const a = { ...c.aliases }; if (e.target.checked) a[nm] = p.label; else delete a[nm]; c.setAliases(a);
                  }} />
                  <span>Your <code>{nm}</code> is <code>{p.label}</code> in the files ({p.why}){p.by === "ai" && <span className="ai-tag">AI</span>}</span>
                </label>
              ))}
            </div>
          )}
          {Object.keys(c.aliases).length > 0 && (
            <p className="muted small">Using: {Object.entries(c.aliases).map(([a, b]) => `${a} = ${b}`).join(", ")}.</p>
          )}

          {gaps && gaps.nodes.length > 0 && (
            <details className="flow-box">
              <summary>{gaps.nodes.length} node(s) in these files have no data from you{gaps.hints.length > 0 && <> <span className="ai-tag">AI</span> {gaps.hints.length} look like peripherals</>}</summary>
              {gaps.hints.length > 0 && (
                <ul style={{ margin: "8px 0", paddingLeft: 20, fontSize: 13 }}>
                  {gaps.hints.map((h) => <li key={h.label}><strong>{h.label}</strong>: looks like {h.component || "a peripheral"} (<code>{h.quote}</code>)</li>)}
                </ul>
              )}
              <div style={{ maxHeight: 200, overflow: "auto", fontSize: 12, fontFamily: "monospace" }}>
                {gaps.nodes.slice(0, 60).map((n, i) => <div key={i}>{n.label || n.name}: {n.compatible}</div>)}
              </div>
              <p className="muted small">Only USB is checked for now. Other components will use the same screens.</p>
            </details>
          )}
        </>
      )}

      <div className="btn-row">
        <button className="btn" onClick={() => c.go(1)}>Back</button>
        <button className="btn btn-primary" onClick={() => c.go(3)} disabled={!c.tree}>Next: check and fix</button>
        {!c.tree && <span className="muted small">Choose the folder and the base file first.</span>}
      </div>
    </div>
  );
}
