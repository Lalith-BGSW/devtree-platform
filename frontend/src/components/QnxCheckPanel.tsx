import { useRef, useState } from "react";
import { qnxCheck, downloadTextAsFile } from "../api/client";
import type { QnxCheckResponse } from "../api/client";
import { LinkedFilesTree } from "./LinkedFilesTree";
import type { QnxValues } from "./QnxPanel";

interface Picked { file: File; path: string; use: boolean }

const WANTED = /\.(dts|dtsi|dtso|txt|cfg|conf)$/i;
const STATUS: Record<string, { label: string; color: string }> = {
  ok: { label: "OK", color: "var(--accent)" },
  wrong: { label: "Wrong, fixed", color: "var(--warn)" },
  missing: { label: "Missing, added", color: "var(--warn)" },
  decision: { label: "Your decision", color: "var(--error, #b3261e)" },
  extra: { label: "Extra, left alone", color: "var(--muted)" },
};

export function QnxCheckPanel({ values, onEditValues }: { values: QnxValues; onEditValues: () => void }) {
  const [picked, setPicked] = useState<Picked[]>([]);
  const [res, setRes] = useState<QnxCheckResponse | null>(null);
  const [format, setFormat] = useState<"linux" | "qnx">("linux");
  const [base, setBase] = useState("");
  const [baseFilter, setBaseFilter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const filesRef = useRef<HTMLInputElement>(null);

  function add(list: FileList | null) {
    if (!list?.length) return;
    const next = [...picked];
    for (const f of Array.from(list)) {
      const path = ((f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name).replace(/\\/g, "/");
      if (!WANTED.test(path)) continue;
      const i = next.findIndex((x) => x.path === path);
      if (i >= 0) next[i] = { file: f, path, use: true };
      else next.push({ file: f, path, use: true });
    }
    next.sort((a, b) => a.path.localeCompare(b.path));
    setPicked(next);
    setRes(null);
  }

  const used = picked.filter((p) => p.use);
  const baseOptions = picked.filter((p) => /\.dts$/i.test(p.path) && (!baseFilter || p.path.toLowerCase().includes(baseFilter.toLowerCase()) || p.path === base));
  const baseOk = used.some((p) => p.path === base);
  const lines = values.spec.split("\n").map((l) => l.split("#")[0].trim()).filter(Boolean);
  const ctrlCount = lines.filter((l) => l.startsWith("[")).length;
  const itemCount = lines.filter((l) => !l.startsWith("[") && l.includes("=")).length;

  async function run(acc: string[]) {
    setBusy(true);
    setError(null);
    try {
      const r = await qnxCheck(used.map((p) => ({ file: p.file, path: p.path })), values.spec, values.guest, values.pdc, acc, base, format);
      setRes(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check failed.");
    } finally {
      setBusy(false);
    }
  }

  function downloadZip() {
    if (!res?.zip_b64) return;
    const bin = atob(res.zip_b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const url = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
    const a = document.createElement("a");
    a.href = url; a.download = "qnx_base_dts_fixed.zip"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  const decisions = res?.items.filter((i) => i.status === "decision") ?? [];
  const [sel, setSel] = useState<string[]>([]);

  return (
    <div className="panel">
      <p className="muted" style={{ marginTop: 0, maxWidth: "70ch" }}>
        Upload the base DTS folder. The files are merged by node path, compared with your values, and wrong or missing entries are fixed in
        <strong> copies</strong>. Your uploaded files are never changed, and the result is read again and re-checked before it is reported.
      </p>

      <div className="card-line" style={{ margin: "0 0 12px" }}>
        <span className="muted">Values: {ctrlCount} controller(s), {itemCount} item(s)</span>
        {" "}<button className="btn btn-small" onClick={onEditValues}>Edit values</button>
        {" "}<label className="muted" style={{ marginLeft: 12 }}>PDC offset{" "}
          <input type="text" aria-label="PDC offset" placeholder="needed for pdc N values" value={values.pdc} onChange={(e) => values.setPdc(e.target.value)} style={{ width: 170 }} />
        </label>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", margin: "0 0 12px" }}>
        <span className="muted">Files are:</span>
        {([["linux", "Linux device tree (.dts / .dtsi)"], ["qnx", "QNX guest pass-through (gvm)"]] as const).map(([k, l]) => (
          <label key={k} style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="radio" name="qfmt" checked={format === k} onChange={() => { setFormat(k); setRes(null); }} /> {l}
          </label>
        ))}
      </div>

      <input ref={folderRef} type="file" style={{ display: "none" }} multiple
        {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      <input ref={filesRef} type="file" style={{ display: "none" }} multiple accept=".dts,.dtsi,.dtso,.txt,.cfg,.conf"
        onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      <div className="btn-row" style={{ marginTop: 0 }}>
        <button className="btn btn-primary" onClick={() => folderRef.current?.click()}>Choose folder</button>
        <button className="btn" onClick={() => filesRef.current?.click()}>Add files</button>
        {picked.length > 0 && <button className="btn" onClick={() => { setPicked([]); setRes(null); }}>Clear all</button>}
      </div>

      {picked.length > 0 && (
        <div style={{ marginTop: 10, maxHeight: 220, overflow: "auto", border: "1px solid var(--line)", borderRadius: 8, padding: "6px 10px" }}>
          {picked.map((p, i) => (
            <label key={p.path} style={{ display: "flex", gap: 8, fontSize: 12, alignItems: "center", padding: "2px 0" }}>
              <input type="checkbox" checked={p.use} onChange={(e) => setPicked(picked.map((x, j) => (j === i ? { ...x, use: e.target.checked } : x)))} />
              <span style={{ overflowWrap: "anywhere" }}>{p.path}</span>
            </label>
          ))}
        </div>
      )}
      {picked.length > 0 && <p className="muted small" style={{ margin: "6px 0 0" }}>{used.length} of {picked.length} file(s) will be read. Only text files such as .dts and .dtsi are listed.</p>}

      {picked.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <label className="muted" style={{ display: "block", marginBottom: 4 }}>
            Base file {format === "linux" ? "(required)" : "(optional)"}: the check starts here and follows its #include lines to every other file
          </label>
          <input type="text" placeholder="Type to narrow the list, e.g. sa8195-vm" value={baseFilter} onChange={(e) => setBaseFilter(e.target.value)}
            style={{ display: "block", marginBottom: 6, width: "100%", maxWidth: 360 }} />
          <select value={base} onChange={(e) => { setBase(e.target.value); setRes(null); }} style={{ maxWidth: "100%" }}>
            <option value="">{format === "linux" ? "Choose a .dts file…" : "All uploaded files"}</option>
            {baseOptions.map((p) => <option key={p.path} value={p.path}>{p.path}</option>)}
          </select>
        </div>
      )}

      <div className="btn-row">
        <button className="btn btn-primary" onClick={() => run([])} disabled={busy || used.length === 0 || !values.spec.trim() || (format === "linux" && !baseOk)}>
          {busy ? "Checking…" : "Check"}
        </button>
        {!values.spec.trim() && <span className="muted small">Add your values on the USB pass-through tab first.</span>}
      </div>

      {res && !res.ok && res.data_problems.map((p, i) => (
        <div key={i} className="validation-item"><span className="rule">{p.level}</span><span>{p.message}</span></div>
      ))}

      {res?.ok && (
        <div style={{ marginTop: 18 }} aria-live="polite">
          <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginBottom: 8 }}>
            {(["ok", "wrong", "missing", "decision", "extra"] as const).map((k) => (
              <span key={k} style={{ color: STATUS[k].color }}>{res.summary?.[k] ?? 0} {STATUS[k].label.toLowerCase()}</span>
            ))}
          </div>

          <div style={{ overflowX: "auto" }}>
            <table className="data-table" style={{ width: "100%", fontSize: 13 }}>
              <thead><tr><th>Item</th><th>Your data</th><th>Base DTS</th><th>Result</th><th>File</th><th>Detail</th></tr></thead>
              <tbody>
                {res.items.map((r) => (
                  <tr key={r.id}>
                    <td>{r.label}</td><td>{r.data}</td><td>{r.base}</td>
                    <td style={{ color: STATUS[r.status].color }}>{STATUS[r.status].label}</td>
                    <td style={{ overflowWrap: "anywhere" }}>{r.file}</td>
                    <td style={{ overflowWrap: "anywhere" }}>
                      {r.status === "decision" ? (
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

          {decisions.length > 0 && (
            <div className="btn-row">
              <button className="btn" disabled={busy || sel.length === 0} onClick={() => run(sel)}>Apply the {sel.length} ticked decision(s) and check again</button>
            </div>
          )}

          {res.verify && (
            <div className="validation-item" style={{ marginTop: 12, borderLeftColor: res.verify.ok ? "var(--accent)" : "var(--warn)" }}>
              <span className="rule">{res.verify.ok ? "verified" : "not verified"}</span>
              <span>
                {res.verify.ok
                  ? "The fixed files were read again together: every item matches your data and the files parse cleanly."
                  : `Still open: ${[...res.verify.pending, ...res.verify.parse_problems].join("; ")}`}
                {res.verify.duplicates.length > 0 && ` Repeated after merging: ${res.verify.duplicates.join("; ")}.`}
                {Object.keys(res.verify.lines_changed).length > 0 && ` Lines changed: ${Object.entries(res.verify.lines_changed).map(([f, n]) => `${f} ${n}`).join(", ")}.`}
              </span>
            </div>
          )}
          {res.reached && res.edges && (
            <LinkedFilesTree reached={res.reached} edges={res.edges} missing={res.missing_includes ?? []} items={res.items}
              changed={res.files.filter((f) => f.changed).map((f) => f.path)} />
          )}
          {res.missing_includes?.map((m, i) => (
            <div key={i} className="validation-item" style={{ borderLeftColor: "var(--error, #b3261e)" }}><span className="rule">file not found</span><span>{m.file} includes "{m.include}", which is not in the uploaded folder.</span></div>
          ))}
          {res.reached && res.missing_includes?.length === 0 && <div className="validation-item"><span className="rule">includes</span><span>Every included file was found.</span></div>}
          {res.notes?.map((n, i) => <div key={i} className="validation-item warning"><span className="rule">note</span><span>{n}</span></div>)}

          <h3 className="sub-title" style={{ marginTop: 16 }}>Changed files</h3>
          {res.files.filter((f) => f.changed).length === 0 ? (
            <p className="muted">Nothing needed changing.</p>
          ) : (
            <>
              {res.files.filter((f) => f.changed).map((f) => (
                <div key={f.path} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, padding: "3px 0" }}>
                  <span style={{ flex: 1, overflowWrap: "anywhere" }}>{f.path}</span>
                  <button className="btn btn-small" onClick={() => downloadTextAsFile(f.path.split("/").pop() || "file.dtsi", f.text)}>Download</button>
                </div>
              ))}
              <div className="btn-row">
                <button className="btn btn-primary" onClick={downloadZip}>Download all as zip (same folder layout, with report)</button>
              </div>
            </>
          )}
          <div className="btn-row">
            <button className="btn" onClick={() => downloadTextAsFile("qnx_check_report.md", res.report_text, "text/markdown")}>Download report</button>
          </div>
        </div>
      )}
    </div>
  );
}
