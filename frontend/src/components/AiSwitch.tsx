import { useAi } from "./AiContext";

export function AiSwitch() {
  const { wanted, setWanted, status, phase, recheck } = useAi();
  const ok = !!status?.configured;
  const label = phase === "checking" ? "checking…" : phase === "unreachable" && !status ? "server not answering" : !ok ? "not configured" : wanted ? "on" : "off";
  const title = ok ? "AI only suggests, drafts and gives a second opinion. Python generates and checks every file."
    : phase === "ready" ? "Not available: set LLM_API_KEY and LLM_DEPLOYMENT in backend/.env and restart the backend."
    : "Waiting for the server to report whether AI is configured. This can take a moment when the server is busy.";
  return (
    <span className="ai-switch-wrap">
      <label className={`ai-switch ${wanted && ok ? "on" : ""}`} title={title}>
        <input type="checkbox" role="switch" checked={wanted && ok} disabled={!ok} onChange={(e) => setWanted(e.target.checked)} />
        <span>Use AI</span>
        <span className="muted small">{label}</span>
      </label>
      {phase === "unreachable" && !status && <button className="btn btn-small" onClick={recheck}>Check again</button>}
    </span>
  );
}
