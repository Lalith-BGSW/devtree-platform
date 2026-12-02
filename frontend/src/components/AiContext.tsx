import { createContext, useContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { aiStatus } from "../api/client";
import type { AiStatus } from "../api/client";

type Phase = "checking" | "ready" | "unreachable";

interface AiState {
  on: boolean;            // the person's switch AND the backend is configured
  wanted: boolean;        // the switch itself
  setWanted: (v: boolean) => void;
  status: AiStatus | null;
  phase: Phase;           // checking: not answered yet (the server may be busy); unreachable: no answer after retries
  recheck: () => void;
}

const Ctx = createContext<AiState>({ on: false, wanted: false, setWanted: () => {}, status: null, phase: "checking", recheck: () => {} });

// Mounted once at the app root, so the answer is already there when a workbook opens. A slow or failed answer never reads as "not configured":
// it shows "checking" and is retried until the server replies.
export function AiProvider({ children }: { children: ReactNode }) {
  const [wanted, setWanted] = useState(false);
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [phase, setPhase] = useState<Phase>("checking");
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let dead = false, timer: number | undefined, tries = 0;
    const ask = () => {
      aiStatus()
        .then((s) => { if (!dead) { setStatus(s); setPhase("ready"); } })
        .catch(() => {
          if (dead) return;
          tries += 1;
          if (tries >= 4) setPhase("unreachable");
          timer = window.setTimeout(ask, Math.min(2000 * tries, 10000));   // keep trying: a busy server answers later
        });
    };
    setPhase("checking");
    ask();
    return () => { dead = true; if (timer) window.clearTimeout(timer); };
  }, [tick]);

  const on = wanted && !!status?.configured;
  return <Ctx.Provider value={{ on, wanted, setWanted, status, phase, recheck: () => setTick((t) => t + 1) }}>{children}</Ctx.Provider>;
}

export const useAi = () => useContext(Ctx);

// One line that says what the AI will do in this tab (or that it is off).
export function AiNote({ what }: { what: string }) {
  const { on, wanted, status, phase } = useAi();
  if (on) return <p className="muted small ai-note">AI is on: {what}</p>;
  if (wanted && phase !== "ready") return <p className="muted small ai-note">AI is switched on; waiting for the server to report its AI settings.</p>;
  if (wanted && !status?.configured) return <p className="muted small ai-note">AI is switched on but not configured on the server (LLM_API_KEY / LLM_DEPLOYMENT).</p>;
  return <p className="muted small ai-note">AI is off: Python only.</p>;
}
