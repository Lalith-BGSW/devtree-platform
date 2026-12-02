import { useEffect, useState } from "react";
import { aiReviewSelfTest, profileInspect, profileSave } from "../api/client";
import type { ProfileInspect, SelfTestResult } from "../api/client";
import { useAi } from "./AiContext";

interface Props { workbookId: string; project: string }

type Role = "primary" | "secondary" | "ignore" | "auto";

// Workbook settings: ONE place, shared by every tab. The profile is data (columns that decide, wording that counts); Python checks it
// against the rows; the AI may propose, a person confirms once per project.
export function SettingsPanel({ workbookId, project }: Props) {
  const { on: aiOn } = useAi();
  const [info, setInfo] = useState<ProfileInspect | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [st, setSt] = useState<SelfTestResult | null>(null);
  const [stBusy, setStBusy] = useState(false);

  async function runSelfTest() {
    setStBusy(true); setSt(null); setError(null);
    try { setSt(await aiReviewSelfTest(workbookId, project)); }
    catch (e) { setError(e instanceof Error ? e.message : "Self-test failed."); }
    finally { setStBusy(false); }
  }

  async function load(profileJson = "", propose = false) {
    setBusy(true); setError(null);
    try {
      const r = await profileInspect(workbookId, project, profileJson, propose);
      setInfo(r);
      if (!profileJson) setText(JSON.stringify(r.profile, null, 2));
      if (propose) {
        const p = r.proposal;
        setNote(p?.status === "ok" ? `AI proposal ready (${(p.dropped ?? []).length} item(s) dropped because no row matched). Review it, then confirm.` : `No AI proposal: ${p?.note ?? "not available"}`);
        if (p?.status === "ok" && p.profile) {
          setText(JSON.stringify(p.profile, null, 2));
          const again = await profileInspect(workbookId, project, JSON.stringify(p.profile), false);
          setInfo({ ...again, proposal: p });
        }
      } else setNote(null);
    } catch (e) { setError(e instanceof Error ? e.message : "Failed."); }
    finally { setBusy(false); }
  }
  useEffect(() => { load(); }, []); // eslint-disable-line

  let prof: Record<string, any> | null = null;
  try { prof = JSON.parse(text); } catch { prof = null; }
  const cols = (prof?.columns ?? {}) as { primary?: string[]; secondary?: string[]; ignore?: string[] };
  const esc = (c: string) => `^${c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`;

  function roleOf(c: string): Role {
    if ((cols.primary ?? []).includes(c)) return "primary";
    if ((cols.secondary ?? []).includes(c)) return "secondary";
    if ((cols.ignore ?? []).includes(esc(c))) return "ignore";
    return "auto";
  }
  function setRole(c: string, r: Role) {
    if (!prof) return;
    const nc = { primary: [...(cols.primary ?? [])].filter((x) => x !== c), secondary: [...(cols.secondary ?? [])].filter((x) => x !== c), ignore: [...(cols.ignore ?? [])].filter((x) => x !== esc(c)) };
    if (r === "primary") nc.primary.push(c);
    if (r === "secondary") nc.secondary.push(c);
    if (r === "ignore") nc.ignore.push(esc(c));
    setText(JSON.stringify({ ...prof, columns: nc }, null, 2));
  }

  async function confirm() {
    setBusy(true); setError(null);
    try { const r = await profileSave(workbookId, project, text); setSaved(r.saved); await load(text); }
    catch (e) { setError(e instanceof Error ? e.message : "Save failed."); setBusy(false); }
  }

  const unfamiliar = !!info && info.unfamiliar.length > 0;

  return (
    <div className="panel">
      <p className="muted" style={{ marginTop: 0, maxWidth: "64ch" }}>
        How this workbook is read, for every tab. Confirm once per project. Nothing here depends on a project name.
      </p>
      {error && <div className="error-banner">{error}</div>}
      {info && (
        <div className={`status ${info.confirmed ? "complete" : unfamiliar ? "problems" : "review"}`} aria-live="polite">
          <h3>{info.confirmed ? "Confirmed for this project" : unfamiliar ? "Wording looks unfamiliar: please check the columns" : "Using the built-in rules, not confirmed yet"}</h3>
          <p>{info.rows} rows. Profile: {info.profile.source ?? "built-in default"}. {info.check.errors.length} error(s), {info.check.warnings.length} rule(s) matched no row (normal: a profile lists more wording than one workbook uses).</p>
          {unfamiliar && <ul>{info.unfamiliar.map((w, i) => <li key={i}>{w}</li>)}</ul>}
          {info.check.errors.length > 0 && <ul>{info.check.errors.map((w, i) => <li key={i}>{w}</li>)}</ul>}
          {note && <p>{note}</p>}
        </div>
      )}
      {info && (
        <>
          <h3 style={{ marginTop: 24 }}>Column roles</h3>
          <p className="muted small">Primary = says what the pin is configured as. Secondary = says what it is used for (lower confidence). Ignore = lists every possible function of the pad.</p>
          <table className="data-table">
            <thead><tr><th>Column</th><th>Filled</th><th>Examples</th><th>Role</th></tr></thead>
            <tbody>
              {info.columns.map((c) => (
                <tr key={c.column}>
                  <td>{c.column}</td><td>{c.filled}</td><td className="muted small">{c.samples.join(" · ")}</td>
                  <td>
                    <select value={roleOf(c.column)} onChange={(e) => setRole(c.column, e.target.value as Role)} aria-label={`Role of ${c.column}`}>
                      <option value="auto">automatic</option><option value="primary">primary</option><option value="secondary">secondary</option><option value="ignore">ignore</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <details style={{ marginTop: 16 }}>
            <summary>Rules (JSON) <span className="hint">wording per peripheral, display roles</span></summary>
            <textarea className="dts-preview" style={{ width: "100%", minHeight: 240 }} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} aria-label="Profile JSON" />
          </details>
          <div className="btn-row" style={{ marginTop: 16 }}>
            <button className="btn" onClick={() => load(text)} disabled={busy || !prof}>Check rules against rows</button>
            <button className="btn" onClick={() => load(text, true)} disabled={busy || !aiOn || !prof} title={aiOn ? "The AI proposes; Python keeps only what matches rows" : "Switch on Use AI (top right) to enable"}>Ask AI to propose</button>
            <button className="btn btn-primary" onClick={confirm} disabled={busy || !prof}>Confirm for this project</button>
          </div>
          {saved && <p className="muted small">Saved as {saved}; every tab uses it from now on.</p>}
        </>
      )}
      <div className="selftest">
        <h3>Test the AI review</h3>
        <p className="muted small">Takes a real Python file from this workbook, breaks one line in a copy, and asks the AI to review the broken copy. Nothing is saved and your files are not touched.</p>
        <button className="btn" onClick={runSelfTest} disabled={stBusy || !aiOn} title={aiOn ? "" : "Switch on Use AI (top right) to enable"}>{stBusy ? "Testing…" : "Run test"}</button>
        {st && st.status !== "ok" && <p className="muted small">{st.notes.join(" ")}</p>}
        {st && st.status === "ok" && (
          <>
            <pre className="dts-preview"><span className="dl del">- {st.original}{"\n"}</span><span className="dl add">+ {st.broken}   (broken on purpose, in the copy only){"\n"}</span></pre>
            <div className={`verdict ${st.result === "caught" ? "good" : "bad"}`}>
              {st.result === "caught" ? "Caught. The AI proposed restoring the original line, and Python accepted it." : st.result === "partly" ? "Partly. The AI changed the broken line, but not back to the workbook's value." : "Missed. The AI did not fix a file that was broken on purpose. It is too lenient; the guide or prompt needs tuning."}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
