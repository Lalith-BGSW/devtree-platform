import type { Env } from "./types";

const CARDS: { key: Env; title: string; note: string }[] = [
  { key: "linux", title: "Linux", note: "Device tree for bare metal or a Linux guest. The pin-mux workbook works as it always has." },
  { key: "qnx", title: "QNX hypervisor", note: "What the guest may reach: memory regions and interrupts (pass-through). This is not a Linux device tree." },
];

export function StepEnvironment({ env, onPick }: { env: Env | null; onPick: (e: Env) => void }) {
  return (
    <div className="panel">
      <h1 className="page-title">Where will this device tree run?</h1>
      <p className="lead">This decides what the next steps check and what they produce.</p>
      <div style={{ display: "flex", gap: 14, flexWrap: "wrap" }}>
        {CARDS.map((c) => (
          <button key={c.key} className={`env-card ${env === c.key ? "on" : ""}`} onClick={() => onPick(c.key)} aria-pressed={env === c.key}>
            <strong>{c.title}</strong>
            <span className="muted">{c.note}</span>
          </button>
        ))}
        <div className="env-card disabled" aria-disabled="true">
          <strong>Another OS</strong>
          <span className="muted">Coming later: a new OS is onboarded from sample files, with AI proposing and Python testing.</span>
        </div>
      </div>
    </div>
  );
}
