import { useState } from "react";
import type { FlowCtx } from "./types";
import { QnxPanel } from "../components/QnxPanel";
import { UploadPanel } from "../components/UploadPanel";
import { AnalysisPanel } from "../components/AnalysisPanel";
import { Workspace } from "../components/Workspace";
import { DatasheetAi } from "./DatasheetAi";
import { RefDocs } from "./RefDocs";

export function StepData({ c }: { c: FlowCtx }) {
  const [open, setOpen] = useState(false);
  const linux = c.env === "linux";
  const lines = c.spec.split("\n").map((l) => l.split("#")[0].trim()).filter(Boolean);
  const nCtrl = lines.filter((l) => l.startsWith("[")).length;
  const nItems = lines.filter((l) => !l.startsWith("[") && l.includes("=")).length;

  return (
    <div className="panel">
      <h1 className="page-title">Your data</h1>
      <p className="lead">
        {linux ? "The pin-mux workbook gives the pin states. The component values below are checked against the base files in the next steps."
               : "Memory regions and interrupts the guest may reach. For now you give them here; Qualcomm's defaults can fill this later."}
      </p>

      {linux && (
        <section className="flow-section">
          {c.analysis && <h2 className="panel-title">Pin-mux workbook</h2>}
          {!c.analysis && <UploadPanel onAnalyzed={(a) => c.setAnalysis(a)} />}
          {c.analysis && c.projects.length === 0 && (
            <AnalysisPanel analysis={c.analysis} onBuilt={(p) => c.setProjects(p)} />
          )}
          {c.analysis && c.projects.length > 0 && (
            <>
              <p className="muted" style={{ marginTop: 0 }}>
                Workbook ready: {c.projects.map((p) => `${p.project} (${p.record_count} pins)`).join(", ")}.
              </p>
              <button className="btn btn-primary" onClick={() => setOpen(!open)}>{open ? "Hide pin-mux generation" : "Open pin-mux generation (UART, SPI, I2C, GPIO, …)"}</button>
              <div style={{ display: open ? undefined : "none", marginTop: 16 }}>
                <Workspace workbookId={c.analysis.workbook_id} projects={c.projects} />
              </div>
            </>
          )}
          <p className="muted small">The workbook is optional for the base-file check. Skip it if you only need to check the files.</p>
        </section>
      )}

      {linux && <RefDocs c={c} />}

      <section className="flow-section">
        <h2 className="panel-title">Component values</h2>
        <p className="muted small" style={{ marginTop: 0 }}>
          {nCtrl} controller(s), {nItems} item(s). Saved in this browser, so a refresh keeps them.
        </p>
        <QnxPanel mode={linux ? "values" : "full"} spec={c.spec} setSpec={c.setSpec} pdc={c.pdc} setPdc={c.setPdc} guest={c.guest} setGuest={c.setGuest} />
        <DatasheetAi onAdd={(t) => c.setSpec((c.spec.trim() ? c.spec.replace(/\s+$/, "") + "\n\n" : "") + t + "\n")} onReplace={(t) => c.setSpec(t + "\n")} />
      </section>

      <div className="btn-row">
        <button className="btn btn-primary" onClick={() => c.go(2)}>Next: base files</button>
      </div>
    </div>
  );
}
