import { useEffect, useState } from "react";
import { ethToolRun, spiToolRun, uartToolRun, i2cToolRun, usbToolRun, gpioToolRun, displayToolRun } from "../api/client";
import { TrustBadge, trustOf } from "./Trust";
import type { Trust } from "./Trust";

interface Props {
  workbookId: string;
  project: string;
  onOpen: (task: string) => void;
}

interface Row { key: string; label: string; trust: Trust | null; pins: number; note: string; error?: string }

const NAMES: [string, string][] = [
  ["usb", "USB"], ["eth", "Ethernet"], ["spi", "SPI"], ["uart", "UART"], ["i2c", "I2C"], ["gpio", "GPIO control"], ["display", "Display"],
];

// Every peripheral is run once with defaults and NO AI, only to learn its state. Nothing here replaces the real tab.
async function probe(workbookId: string, project: string, key: string): Promise<Row> {
  const label = NAMES.find((n) => n[0] === key)![1];
  try {
    let files: { role?: string; text?: string }[] = [], pins = 0, note = "";
    if (key === "usb") {
      const r = await usbToolRun(workbookId, { project });
      files = r.files ?? []; pins = r.overview?.pin_states ?? 0;
      note = r.overview ? `${r.overview.open_decisions} decision(s) open` : "";
    } else if (key === "gpio") {
      const r = await gpioToolRun(workbookId, { project });
      files = r.files ?? []; pins = r.overview.pin_states; note = `${r.overview.open_decisions} decision(s) open`;
    } else if (key === "display") {
      const r = await displayToolRun(workbookId, { project });
      files = r.files ?? []; pins = r.overview.pin_states; note = `${r.overview.open_decisions} decision(s) open`;
    } else {
      const run = { eth: ethToolRun, spi: spiToolRun, uart: uartToolRun, i2c: i2cToolRun }[key as "eth"];
      const r = await run(workbookId, { project, families: [] });
      files = r.files ?? []; pins = r.overview.pin_states; note = `${r.overview.open_decisions} decision(s) open, ${r.overview.left_out} left out`;
    }
    const trust = trustOf(files);
    return { key, label, trust, pins, note: trust === "nothing" ? "No related rows in this workbook." : note };
  } catch (e) {
    return { key, label, trust: null, pins: 0, note: "", error: e instanceof Error ? e.message : "failed" };
  }
}

export function OverviewPanel({ workbookId, project, onOpen }: Props) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    setBusy(true);
    const out: Row[] = [];
    for (const n of NAMES) {            // one at a time: the server stays free for other requests between runs
      out.push(await probe(workbookId, project, n[0]));
      setRows([...out, ...NAMES.slice(out.length).map((m) => ({ key: m[0], label: m[1], trust: null, pins: 0, note: "Checking..." } as Row))]);
    }
    setBusy(false);
  }
  useEffect(() => { load(); /* once per project; the panel is keyed by project */ }, []); // eslint-disable-line

  return (
    <div className="panel">
      <p className="muted" style={{ marginTop: 0, maxWidth: "64ch" }}>
        Every peripheral in this project and how far its output can be trusted. This is computed with defaults and without AI; open a tab to generate with your own options.
      </p>
      <table className="data-table" style={{ marginTop: 12 }}>
        <thead><tr><th>Peripheral</th><th>State</th><th>Pin states</th><th>Notes</th><th /></tr></thead>
        <tbody>
          {(rows ?? NAMES.map((n) => ({ key: n[0], label: n[1], trust: null, pins: 0, note: "Checking…" } as Row))).map((r) => (
            <tr key={r.key}>
              <td>{r.label}</td>
              <td>{r.error ? <span className="trust trust-nothing">Could not run</span> : r.trust ? <TrustBadge trust={r.trust} /> : <span className="muted">…</span>}</td>
              <td>{r.trust && r.trust !== "nothing" ? r.pins : ""}</td>
              <td className="muted small">{r.error ?? r.note}</td>
              <td><button className="btn btn-small" onClick={() => onOpen(r.key)}>Open</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="btn-row" style={{ marginTop: 16 }}>
        <button className="btn" onClick={load} disabled={busy}>{busy ? "Checking…" : "Check again"}</button>
      </div>
    </div>
  );
}
