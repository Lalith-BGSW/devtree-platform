import { useState } from "react";
import type { QnxCheckResponse, DtsTree, RefDoc, RefItem } from "./api/client";
import { AiSwitch } from "./components/AiSwitch";
import { clearPersisted, usePersisted } from "./lib/persist";
import type { ProjectSummary, WorkbookAnalysis } from "./types";
import type { AiSummary, Env, FlowCtx, Picked } from "./flow/types";
import { StepEnvironment } from "./flow/StepEnvironment";
import { StepData } from "./flow/StepData";
import { StepBase } from "./flow/StepBase";
import { StepCheck } from "./flow/StepCheck";
import { StepExport } from "./flow/StepExport";

const STEPS = ["Environment", "Data", "Base files", "Check and fix", "Export"];
const KEYS = ["env", "spec", "pdc", "guest", "base", "aliases", "refDocs", "evidence"];

export default function Flow() {
  const [env, setEnv] = usePersisted<Env | null>("env", null);
  const [spec, setSpec] = usePersisted("spec", "");
  const [pdc, setPdc] = usePersisted("pdc", "");
  const [guest, setGuest] = usePersisted("guest", "");
  const [base, setBase] = usePersisted("base", "");
  const [aliases, setAliases] = usePersisted<Record<string, string>>("aliases", {});
  const [refDocs, setRefDocs] = usePersisted<RefDoc[]>("refDocs", []);
  const [evidence, setEvidence] = usePersisted<Record<string, RefItem>>("evidence", {});
  const [step, setStep] = useState(env ? 1 : 0);
  const [picked, setPicked] = useState<Picked[]>([]);
  const [tree, setTree] = useState<DtsTree | null>(null);
  const [res, setRes] = useState<QnxCheckResponse | null>(null);
  const [placement, setPlacement] = useState<Record<string, string>>({});
  const [summary, setSummary] = useState<AiSummary | null>(null);
  const [analysis, setAnalysis] = useState<WorkbookAnalysis | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [epoch, setEpoch] = useState(0);

  function reset() {
    clearPersisted(KEYS);
    setEnv(null); setSpec(""); setPdc(""); setGuest(""); setBase(""); setAliases({}); setRefDocs([]); setEvidence({});
    setStep(0); setPicked([]); setTree(null); setRes(null); setPlacement({}); setSummary(null);
    setAnalysis(null); setProjects([]); setEpoch((e) => e + 1);
  }

  const ctx: FlowCtx | null = env ? {
    env, spec, setSpec, pdc, setPdc, guest, setGuest, picked, setPicked, base, setBase, aliases, setAliases,
    tree, setTree, res, setRes, placement, setPlacement, summary, setSummary, analysis, setAnalysis, projects, setProjects,
    refDocs, setRefDocs, evidence, setEvidence,
    go: setStep,
  } : null;

  return (
    <div className="app-shell" key={epoch}>
      <header className="app-header">
        <span className="app-title">PinMux to Device Tree</span>
        <span className="app-file">
          {env && <span className="sheet-name">{env === "linux" ? "Linux" : "QNX hypervisor"}</span>}
          <AiSwitch />
          <button className="btn btn-small" onClick={reset}>Start over</button>
        </span>
      </header>

      <main className="app-main">
        <ol className="steps" aria-label="Progress">
          {STEPS.map((s, i) => (
            <li key={s} className={i === step ? "active" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined}>
              <button className="step-btn" disabled={i > 0 && !env} onClick={() => setStep(i)}>
                <span className="n">{i < step ? "✓" : i + 1}</span>
                {s}
              </button>
            </li>
          ))}
        </ol>

        {step === 0 && <StepEnvironment env={env} onPick={(e) => { setEnv(e); setRes(null); setTree(null); setStep(1); }} />}
        {ctx && (
          <>
            <div style={{ display: step === 1 ? undefined : "none" }}><StepData c={ctx} /></div>
            {step === 2 && <StepBase c={ctx} />}
            {step === 3 && <StepCheck c={ctx} />}
            {step === 4 && <StepExport c={ctx} />}
          </>
        )}
      </main>
    </div>
  );
}
