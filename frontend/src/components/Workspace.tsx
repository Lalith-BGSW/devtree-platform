import { useState } from "react";
import { downloadDtsUrl, downloadTextAsFile, exportRecordsUrl, exportMdUrl, generateDts } from "../api/client";
import type { GenerateDtsResponse, ProjectSummary } from "../types";
import { DtsUpdatePanel } from "./DtsUpdatePanel";
import { PeripheralExtractPanel } from "./PeripheralExtractPanel";
import { UsbToolPanel } from "./UsbToolPanel";
import { EthToolPanel } from "./EthToolPanel";
import { SpiToolPanel } from "./SpiToolPanel";
import { GpioToolPanel } from "./GpioToolPanel";
import { QnxPanel } from "./QnxPanel";
import { QnxCheckPanel } from "./QnxCheckPanel";
import { DisplayToolPanel } from "./DisplayToolPanel";
import { UartToolPanel } from "./UartToolPanel";
import { I2cToolPanel } from "./I2cToolPanel";
import { CombinedPanel } from "./CombinedPanel";
import { useAi } from "./AiContext";
import { OverviewPanel } from "./OverviewPanel";
import { SettingsPanel } from "./SettingsPanel";

interface Props {
  workbookId: string;
  projects: ProjectSummary[];
}

type Task = "overview" | "settings" | "usb" | "eth" | "spi" | "uart" | "i2c" | "gpio" | "display" | "qnx" | "qnxcheck" | "all" | "update" | "other" | "export";
type Target = "linux" | "qnx";

const TARGETS: { key: Target; label: string; note: string }[] = [
  { key: "linux", label: "Linux device tree", note: "Pin states and nodes for Linux, on bare metal and in the guest." },
  { key: "qnx", label: "QNX hypervisor", note: "What the guest may reach: memory regions and interrupts. This is not a Linux device tree." },
];

// tabs that belong to one target; Export and Settings are shared and always sit at the right
const TARGET_TASKS: Record<Target, { key: Task; label: string }[]> = {
  linux: [
    { key: "overview", label: "Overview" },
    { key: "usb", label: "USB" },
    { key: "eth", label: "Ethernet" },
    { key: "spi", label: "SPI" },
    { key: "uart", label: "UART" },
    { key: "i2c", label: "I2C" },
    { key: "gpio", label: "GPIO" },
    { key: "display", label: "Display" },
    { key: "all", label: "Combined" },
    { key: "update", label: "Update" },
    { key: "other", label: "Other" },
  ],
  qnx: [
    { key: "qnx", label: "USB pass-through" },
    { key: "qnxcheck", label: "Check base DTS" },
  ],
};

const SHARED_TASKS: { key: Task; label: string }[] = [
  { key: "export", label: "Export" },
  { key: "settings", label: "Settings" },
];

function AiSwitch() {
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

export function Workspace(props: Props) {
  return <WorkspaceInner {...props} />;
}

function WorkspaceInner({ workbookId, projects }: Props) {
  const [activeProject, setActiveProject] = useState(projects[0]?.project ?? "");
  const [qnxSpec, setQnxSpec] = useState("");
  const [qnxPdc, setQnxPdc] = useState("");
  const [qnxGuest, setQnxGuest] = useState("");
  const qnxValues = { spec: qnxSpec, setSpec: setQnxSpec, pdc: qnxPdc, setPdc: setQnxPdc, guest: qnxGuest, setGuest: setQnxGuest };
  const [target, setTarget] = useState<Target>("linux");
  const [lastTab, setLastTab] = useState<Record<Target, Task>>({ linux: "overview", qnx: "qnx" });
  const [task, setTaskRaw] = useState<Task>("overview");
  const setTask = (t: Task) => {
    setTaskRaw(t);
    if (TARGET_TASKS.qnx.some((x) => x.key === t)) setLastTab((l) => ({ ...l, qnx: t }));
    else if (TARGET_TASKS.linux.some((x) => x.key === t)) setLastTab((l) => ({ ...l, linux: t }));
  };
  function switchTarget(t: Target) {
    setTarget(t);
    setTaskRaw(lastTab[t]);
  }

  const [dts, setDts] = useState<GenerateDtsResponse | null>(null);
  const [generating, setGenerating] = useState(false);
  const [genQuery, setGenQuery] = useState("full");
  const [error, setError] = useState<string | null>(null);

  const current = projects.find((p) => p.project === activeProject);

  function switchProject(p: string) {
    setActiveProject(p);
    setDts(null);
    setError(null);
  }

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    try {
      setDts(await generateDts(workbookId, activeProject, genQuery || "full"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Generation failed.");
    } finally {
      setGenerating(false);
    }
  }

  // Each task stays mounted while hidden, so switching tabs never throws away a result.
  const show = (t: Task) => ({ display: task === t ? undefined : ("none" as const) });

  return (
    <div>
      <div className="topbar">
        {SHARED_TASKS.map((t) => (
          <button key={t.key} className={`btn btn-small ${task === t.key ? "btn-primary" : ""}`} onClick={() => setTask(t.key)}>
            {t.label}
          </button>
        ))}
        <AiSwitch />
      </div>
      {projects.length > 1 ? (
        <div className="project-tabs" role="tablist" aria-label="Project">
          {projects.map((p) => (
            <button
              key={p.project}
              role="tab"
              aria-selected={p.project === activeProject}
              className={`project-tab ${p.project === activeProject ? "active" : ""}`}
              onClick={() => switchProject(p.project)}
            >
              {p.project}
            </button>
          ))}
          {current && <span className="muted" style={{ alignSelf: "center" }}>{current.record_count} pins</span>}
        </div>
      ) : (
        <h1 className="page-title">
          {activeProject}
          {current ? <span className="muted" style={{ fontWeight: 400, fontSize: 16 }}> &nbsp;{current.record_count} pins</span> : null}
        </h1>
      )}

      <div className="target-bar">
        <div className="seg" role="tablist" aria-label="Target">
          {TARGETS.map((t) => (
            <button
              key={t.key}
              role="tab"
              aria-selected={target === t.key}
              className={`seg-btn ${target === t.key ? "active" : ""}`}
              onClick={() => switchTarget(t.key)}
            >
              {t.label}
            </button>
          ))}
        </div>
        <span className="target-note">{TARGETS.find((t) => t.key === target)?.note}</span>
      </div>

      <div className="tabs" role="tablist" aria-label="What do you want to do?">
        {TARGET_TASKS[target].map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={task === t.key}
            className={`tab ${task === t.key ? "active" : ""}`}
            onClick={() => setTask(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div style={show("overview")}>
        <OverviewPanel key={activeProject} workbookId={workbookId} project={activeProject} onOpen={(k) => setTask(k as Task)} />
      </div>

      <div style={show("settings")}>
        <SettingsPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("usb")}>
        <UsbToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("eth")}>
        <EthToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("spi")}>
        <SpiToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("uart")}>
        <UartToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("i2c")}>
        <I2cToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("display")}>
        <DisplayToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>
      <div style={show("gpio")}>
        <GpioToolPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("qnx")}>
        <QnxPanel {...qnxValues} />
      </div>

      <div style={show("qnxcheck")}>
        <QnxCheckPanel values={qnxValues} onEditValues={() => setTask("qnx")} />
      </div>

      <div style={show("all")}>
        <CombinedPanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("update")}>
        <DtsUpdatePanel key={activeProject} workbookId={workbookId} project={activeProject} />
      </div>

      <div style={show("other")}>
        <PeripheralExtractPanel key={activeProject} workbookId={workbookId} project={activeProject} />

        <hr className="divider" />

        <div className="panel">
          <h2 className="panel-title">Draft for any signal group</h2>
          <p className="muted" style={{ marginTop: 0 }}>
            Type a word such as "bluetooth uart", or "full" for the whole project. Output levels are left for you to state.
          </p>
          {error && <div className="error-banner">{error}</div>}
          <div className="chat-input-row" style={{ marginBottom: 16 }}>
            <input
              type="text"
              aria-label="Signal group"
              value={genQuery}
              onChange={(e) => setGenQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleGenerate()}
            />
            <button className="btn btn-primary" onClick={handleGenerate} disabled={generating}>
              {generating ? "Generating…" : "Generate"}
            </button>
          </div>

          {dts && (
            <>
              <div className="code-wrap">
                <pre className="dts-preview">{dts.dts_text}</pre>
              </div>
              {dts.validation.length > 0 && (
                <div className="validation-list">
                  {dts.validation.map((v, i) => (
                    <div key={i} className={`validation-item ${v.severity}`}>
                      <span className="rule">{v.rule}</span>
                      <span>{v.message}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="btn-row">
                <a className="btn btn-primary" href={downloadDtsUrl(workbookId, activeProject)} download={`${activeProject.toLowerCase()}.dtsi`}>
                  Download .dtsi
                </a>
                {dts.review_report && (
                  <button
                    className="btn"
                    onClick={() => downloadTextAsFile(`${activeProject.toLowerCase()}_review_report.html`, dts.review_report, "text/html")}
                  >
                    Download review report
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      <div style={show("export")}>
        <div className="panel">
          <h2 className="panel-title">Export the workbook data</h2>
          <p className="muted" style={{ marginTop: 0 }}>The parsed pin records, for other tools or for reading.</p>
          <div className="files">
            <div className="file-row">
              <span>{activeProject} pin records (JSON)</span>
              <a className="btn btn-small" href={exportRecordsUrl(workbookId, activeProject)} download={`${activeProject.toLowerCase()}_records.json`}>Download</a>
            </div>
            <div className="file-row">
              <span>{activeProject} pinmux reference (Markdown)</span>
              <a className="btn btn-small" href={exportMdUrl(workbookId, activeProject)} download={`${activeProject.toLowerCase()}_database_export.md`}>Download</a>
            </div>
            <div className="file-row">
              <span>All projects (JSON)</span>
              <a className="btn btn-small" href={exportRecordsUrl(workbookId)} download="workbook_records.json">Download</a>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
