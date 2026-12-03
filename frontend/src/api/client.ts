import type {
  WorkbookAnalysis, ProjectSummary, ChatQueryResponse, GenerateDtsResponse,
  DtsBatchUpdateResponse,
  EntityRoleConfirmation, UsbToolRunResponse, UsbToolVerifyResponse, EthToolResponse, SpiToolResponse, UartToolResponse, I2cToolResponse, CombinedToolResponse, GenericPreviewResponse, GpioToolResponse, DisplayToolResponse,
} from "../types";

const BASE = "/api";

export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
    }
  }
  const focused = document.activeElement;
  const selection = window.getSelection();
  const ranges = selection ? Array.from({ length: selection.rangeCount }, (_, index) => selection.getRangeAt(index).cloneRange()) : [];
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.readOnly = true;
  textarea.style.position = "fixed";
  textarea.style.top = "0";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  try {
    textarea.focus({ preventScroll: true });
    textarea.select();
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    textarea.remove();
    if (focused instanceof HTMLElement) focused.focus({ preventScroll: true });
    if (selection) {
      selection.removeAllRanges();
      ranges.forEach((range) => selection.addRange(range));
    }
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function uploadWorkbook(file: File): Promise<WorkbookAnalysis> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/workbook/upload`, { method: "POST", body: form });
  return handle<WorkbookAnalysis>(res);
}

export async function buildWorkbook(workbookId: string): Promise<ProjectSummary[]> {
  const res = await fetch(`${BASE}/workbook/${workbookId}/build`, { method: "POST" });
  return handle<ProjectSummary[]>(res);
}

export async function classifySchema(
  workbookId: string, schemaName: string, roleConfirmations: EntityRoleConfirmation[],
): Promise<ProjectSummary[]> {
  const res = await fetch(`${BASE}/workbook/${workbookId}/classify-schema`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      workbook_id: workbookId, schema_name: schemaName, role_confirmations: roleConfirmations,
    }),
  });
  return handle<ProjectSummary[]>(res);
}

export async function queryProject(
  workbookId: string, project: string, message: string,
): Promise<ChatQueryResponse> {
  const res = await fetch(`${BASE}/query`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workbook_id: workbookId, project, message }),
  });
  return handle<ChatQueryResponse>(res);
}

export async function generateDts(
  workbookId: string, project: string, query: string,
): Promise<GenerateDtsResponse> {
  const res = await fetch(`${BASE}/generate-dts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workbook_id: workbookId, project, query }),
  });
  return handle<GenerateDtsResponse>(res);
}

export function downloadDtsUrl(workbookId: string, project: string): string {
  return `${BASE}/download-dts/${workbookId}/${project}`;
}

export function exportRecordsUrl(workbookId: string, project?: string): string {
  return project
    ? `${BASE}/workbook/${workbookId}/export-records/${project}`
    : `${BASE}/workbook/${workbookId}/export-records`;
}

export async function batchUpdateDts(
  workbookId: string, project: string, files: File[], outputFilenames: string[],
  useAiFallback: boolean = false,
): Promise<DtsBatchUpdateResponse> {
  const form = new FormData();
  form.append("project", project);
  form.append("output_filenames", JSON.stringify(outputFilenames));
  form.append("use_ai_fallback", String(useAiFallback));
  for (const f of files) form.append("files", f);
  const res = await fetch(`${BASE}/workbook/${workbookId}/dts-update`, {
    method: "POST",
    body: form,
  });
  return handle<DtsBatchUpdateResponse>(res);
}

/** Triggers a client-side download of in-memory text content under a
 * given filename - needed because updated/remainder DTS content comes
 * back as JSON strings, not a server-streamed file. */
export function downloadTextAsFile(filename: string, content: string, mimeType: string = "text/plain"): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportMdUrl(workbookId: string, project: string): string {
  return `${BASE}/workbook/${workbookId}/export-md/${encodeURIComponent(project)}`;
}

export async function fetchPeripheralSummary(
  workbookId: string, project: string, keyword: string,
): Promise<{ mdText: string; matchedCount: number }> {
  const res = await fetch(
    `${BASE}/workbook/${workbookId}/peripheral/${encodeURIComponent(project)}/summary?keyword=${encodeURIComponent(keyword)}`,
  );
  if (!res.ok) throw new Error(await res.text());
  const mdText = await res.text();
  const matchedCount = Number(res.headers.get("X-Matched-Count") ?? "0");
  return { mdText, matchedCount };
}

export async function fetchPeripheralDts(
  workbookId: string, project: string, keyword: string,
): Promise<GenerateDtsResponse> {
  const res = await fetch(
    `${BASE}/workbook/${workbookId}/peripheral/${encodeURIComponent(project)}/dts?keyword=${encodeURIComponent(keyword)}`,
  );
  return handle<GenerateDtsResponse>(res);
}

export async function usbToolProjects(workbookId: string): Promise<{ projects: string[] }> {
  const res = await fetch(`${BASE}/workbook/${workbookId}/usb-tool/projects`);
  return handle(res);
}

export interface UsbToolRunOptions {
  project: string;
  pattern?: "auto" | "controller" | "regulator";
  vbusPin?: string[];
  insertAfter?: string;
  noUpdate?: boolean;
  aiAdvice?: boolean;
  aiPropose?: boolean;
  roles?: string[];
  includePins?: string[];
  excludePins?: string[];
  templateFiles?: File[];
  aiSuggest?: boolean;
  levelSource?: string;
  kernel?: string;
  kernelBase?: string;
  facts?: string;
  aiDraftFile?: File | null;
  docsFiles?: File[];
  dtsFile?: File | null;
  overlayFile?: File | null;
}

export async function usbToolRun(workbookId: string, opts: UsbToolRunOptions): Promise<UsbToolRunResponse> {
  const form = new FormData();
  form.append("project", opts.project);
  form.append("pattern", opts.pattern ?? "auto");
  (opts.vbusPin ?? []).forEach((v) => form.append("vbus_pin", v));
  if (opts.insertAfter) form.append("insert_after", opts.insertAfter);
  form.append("no_update", String(opts.noUpdate ?? false));
  form.append("ai_advice", String(opts.aiAdvice ?? false));
  form.append("ai_propose", String(opts.aiPropose ?? false));
  (opts.roles ?? []).forEach((v) => form.append("roles", v));
  (opts.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (opts.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  (opts.templateFiles ?? []).forEach((f) => form.append("templates", f));
  form.append("ai_suggest", String(opts.aiSuggest ?? false));
  form.append("level_source", opts.levelSource ?? "convention");
  if (opts.kernel && opts.kernel.trim()) form.append("kernel", opts.kernel.trim());
  if (opts.kernelBase && opts.kernelBase.trim()) form.append("kernel_base", opts.kernelBase.trim());
  form.append("facts", opts.facts ?? "");
  if (opts.aiDraftFile) form.append("ai_draft", opts.aiDraftFile);
  (opts.docsFiles ?? []).forEach((f) => form.append("docs", f));
  if (opts.dtsFile) form.append("dts", opts.dtsFile);
  if (opts.overlayFile) form.append("overlay", opts.overlayFile);
  const res = await fetch(`${BASE}/workbook/${workbookId}/usb-tool/update-or-generate`, {
    method: "POST", body: form,
  });
  return handle<UsbToolRunResponse>(res);
}

export async function usbToolVerify(
  workbookId: string, project: string, dtsFile: File, existingFiles: File[] = [], allPins = false,
): Promise<UsbToolVerifyResponse> {
  const form = new FormData();
  form.append("project", project);
  form.append("all_pins", String(allPins));
  form.append("dts", dtsFile);
  existingFiles.forEach((f) => form.append("existing", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/usb-tool/verify`, {
    method: "POST", body: form,
  });
  return handle<UsbToolVerifyResponse>(res);
}

export interface DtsCheckResponse {
  report_text: string;
  counts: { unreferenced: number; undefined: number; duplicates: number; no_state: number; claimed: number };
}

/** Cross-file checks: unreferenced / undefined / duplicate pin-state labels and workbook pins no state claims. Changes nothing. */
export async function dtsCheck(
  workbookId: string, project: string, files: File[], reference: File[] = [],
): Promise<DtsCheckResponse> {
  const form = new FormData();
  form.append("project", project);
  files.forEach((f) => form.append("files", f));
  reference.forEach((f) => form.append("reference", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/dts-check`, { method: "POST", body: form });
  return handle<DtsCheckResponse>(res);
}

export interface QnxPassResponse {
  ok: boolean;
  text: string;
  gvm: string;
  dtsi_loc: string;
  dtsi_intr: string;
  problems: { level: "error" | "warning"; message: string }[];
  summary: { controllers: number; regions: number; interrupts: number };
}

/** QNX pass-through lines from values the user supplies. */
export async function qnxPass(spec: string, guest: string, pdcOffset: string): Promise<QnxPassResponse> {
  const res = await fetch(`${BASE}/qnx-pass`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ spec, guest, pdc_offset: pdcOffset }),
  });
  return handle<QnxPassResponse>(res);
}

/** Reads core base, PHY base and interrupts out of a Linux USB .dtsi. */
export async function qnxExtract(text: string, pdcOffset: string): Promise<{ spec: string; notes: string[] }> {
  const res = await fetch(`${BASE}/qnx-pass/extract`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, pdc_offset: pdcOffset }),
  });
  return handle<{ spec: string; notes: string[] }>(res);
}

export interface QnxCheckItem {
  id: string; kind: "loc" | "intr" | "node"; label: string; status: "ok" | "wrong" | "missing" | "decision" | "extra";
  data: string; base: string; file: string; detail: string; component?: string;
  place?: { suggested: string; files: string[]; can_new?: boolean };
  held?: boolean;      // a change read from a document that waits for the person's OK
}
export interface QnxCheckResponse {
  ok: boolean;
  summary?: Record<string, number>;
  items: QnxCheckItem[];
  verify?: { ok: boolean; pending: string[]; decisions: string[]; parse_problems: string[]; duplicates: string[]; lines_changed: Record<string, number> };
  notes?: string[];
  missing_includes?: { file: string; include: string }[];
  files: { path: string; changed: boolean; text: string }[];
  report_text: string;
  zip_b64?: string;
  data_problems: { level: "error" | "warning"; message: string }[];
  reached?: string[];
  edges?: [string, string][];
  headers?: string[];
  diffs?: Record<string, string>;
}

/** Check a folder of QNX base DTS files against the user's values. Uploaded files are never changed; fixes come back as copies. */
export async function qnxCheck(
  files: { file: File; path: string }[], spec: string, guest: string, pdcOffset: string, accept: string[],
  base = "", format: "linux" | "qnx" = "qnx", placement: Record<string, string> | null = null, aliases: Record<string, string> = {}, hold: string[] = [],
): Promise<QnxCheckResponse> {
  const form = new FormData();
  form.append("spec", spec);
  form.append("guest", guest || "guest");
  form.append("pdc_offset", pdcOffset);
  form.append("accept", accept.join(","));
  form.append("base", base);
  form.append("format", format);
  if (placement) form.append("placement", JSON.stringify(placement));   // {} = ask where each missing item goes
  if (Object.keys(aliases).length) form.append("aliases", JSON.stringify(aliases));
  if (hold.length) form.append("hold", hold.join(","));                    // items read from documents: analysed, applied only when ticked
  files.forEach((f) => form.append("files", f.file, f.path));
  const res = await fetch(`${BASE}/qnx-check`, { method: "POST", body: form });
  return handle<QnxCheckResponse>(res);
}

export interface RefDoc { set?: string; doc_id: string; name: string; component: string; pages: number; chunks: number; tables: number; map_lines: number }
export interface RefItem {
  id: string; controller: string; key: string; kind: "loc" | "intr"; value: number; doc: string; page: number; quote: string;
  source: "table" | "ai"; review: boolean; note?: string; conflict?: string;
}
export interface RefRead {
  ok: boolean; component: string; spec: string; items: RefItem[]; notes: string[];
  searched: { question: string; queries: string[]; pages: string[]; result: string }[];
  docs: { doc_id: string; name: string }[];
}

/** A private id for this browser: the server keeps each person's reference documents apart by it, and drops them after hours of no use. */
export function sessionId(): string {
  const key = "devtree.sid";
  try {
    let v = window.localStorage.getItem(key);
    if (!v || !/^[A-Za-z0-9_-]{8,64}$/.test(v)) {
      const rnd = (window.crypto && "randomUUID" in window.crypto) ? window.crypto.randomUUID() : Array.from({ length: 4 }, () => Math.random().toString(36).slice(2)).join("");
      v = rnd.slice(0, 64);
      window.localStorage.setItem(key, v);
    }
    return v;
  } catch {
    return memorySid;
  }
}
const memorySid = "m" + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
const sidHeader = (): Record<string, string> => ({ "X-Session": sessionId() });

/** Reference documents (PDF or text) for one component. They stay in server memory only. */
export async function refIngest(component: string, files: File[]): Promise<{ docs: RefDoc[] }> {
  const form = new FormData();
  form.append("component", component);
  files.forEach((f) => form.append("files", f, f.name));
  return handle<{ docs: RefDoc[] }>(await fetch(`${BASE}/ref/ingest`, { method: "POST", body: form, headers: sidHeader() }));
}
export async function refRead(component: string, docIds: string[], ai: boolean): Promise<RefRead> {
  return handle<RefRead>(await fetch(`${BASE}/ref/read`, { method: "POST", headers: { "Content-Type": "application/json", ...sidHeader() }, body: JSON.stringify({ component, doc_ids: docIds, ai }) }));
}
export interface RefAiTest {
  ok: boolean; note?: string; calls: number; seconds?: number;
  tables?: { doc: string; page: number; key: number; found: number; extra: string[]; missed: string[]; dropped: number }[];
  quiet?: { doc: string; page: number; invented: string[]; dropped: number }[];
  address?: { controller: string; key: string; ai: string | null; right: boolean; result: string }[];
  score?: { rows_found: string; extra_on_table_pages: number; dropped_by_python: number; invented_on_quiet_pages: number; addresses_right: string };
}
/** How good is the AI on these documents? Python's exact table reading is the answer key. */
export async function refAiTest(component: string, docIds: string[]): Promise<RefAiTest> {
  return handle<RefAiTest>(await fetch(`${BASE}/ref/ai-test`, { method: "POST", headers: { "Content-Type": "application/json", ...sidHeader() }, body: JSON.stringify({ component, doc_ids: docIds }) }));
}
export async function refForget(docIds: string[]): Promise<void> {
  await fetch(`${BASE}/ref/forget`, { method: "POST", headers: { "Content-Type": "application/json", ...sidHeader() }, body: JSON.stringify({ doc_ids: docIds }) });
}

export interface DtsTree {
  ok: boolean;
  reached: string[];
  edges: [string, string][];
  headers: string[];
  missing_includes: { file: string; include: string }[];
  inventory: { label: string; name: string; compatible: string; file: string }[];
  controllers: { label: string; addr: number | null; file: string }[];
}

/** What a base file reaches through #include, before any data is checked. */
export async function dtsTree(files: { file: File; path: string }[], base: string): Promise<DtsTree> {
  const form = new FormData();
  form.append("base", base);
  files.forEach((f) => form.append("files", f.file, f.path));
  const res = await fetch(`${BASE}/dts-tree`, { method: "POST", body: form });
  return handle<DtsTree>(res);
}

/** AI help for the base-DTS check. Python validates every answer; with ai=false only the Python part comes back. */
export async function dtsAi<T = Record<string, unknown>>(task: string, payload: unknown, ai: boolean): Promise<T> {
  const res = await fetch(`${BASE}/dts-ai`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task, payload, ai }) });
  return handle<T>(res);
}

export interface AiStatus {
  configured: boolean;
  deployment: string | null;
  features: string[];
  key_present: boolean;
}

export async function aiStatus(): Promise<AiStatus> {
  const res = await fetch(`${BASE}/ai/status`);
  return handle<AiStatus>(res);
}

export interface EthToolOptions {
  project: string;
  families: string[];
  includePins?: string[];
  excludePins?: string[];
  aiCheck?: boolean;
  kernel?: string;
  kernelBase?: string;
  templateFiles?: File[];
}

export async function ethToolRun(workbookId: string, o: EthToolOptions): Promise<EthToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  o.families.forEach((f) => form.append("families", f));
  (o.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (o.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  form.append("ai_check", String(o.aiCheck ?? false));
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  if (o.kernelBase && o.kernelBase.trim()) form.append("kernel_base", o.kernelBase.trim());
  (o.templateFiles ?? []).forEach((f) => form.append("templates", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/eth-tool/generate`, { method: "POST", body: form });
  return handle<EthToolResponse>(res);
}

export async function spiToolRun(workbookId: string, o: EthToolOptions): Promise<SpiToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  o.families.forEach((f) => form.append("families", f));
  (o.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (o.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  form.append("ai_check", String(o.aiCheck ?? false));
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  if (o.kernelBase && o.kernelBase.trim()) form.append("kernel_base", o.kernelBase.trim());
  (o.templateFiles ?? []).forEach((f) => form.append("templates", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/spi-tool/generate`, { method: "POST", body: form });
  return handle<SpiToolResponse>(res);
}

export async function uartToolRun(workbookId: string, o: EthToolOptions): Promise<UartToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  o.families.forEach((f) => form.append("families", f));
  (o.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (o.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  form.append("ai_check", String(o.aiCheck ?? false));
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  if (o.kernelBase && o.kernelBase.trim()) form.append("kernel_base", o.kernelBase.trim());
  (o.templateFiles ?? []).forEach((f) => form.append("templates", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/uart-tool/generate`, { method: "POST", body: form });
  return handle<UartToolResponse>(res);
}

export async function i2cToolRun(workbookId: string, o: EthToolOptions): Promise<I2cToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  o.families.forEach((f) => form.append("families", f));
  (o.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (o.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  form.append("ai_check", String(o.aiCheck ?? false));
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  if (o.kernelBase && o.kernelBase.trim()) form.append("kernel_base", o.kernelBase.trim());
  (o.templateFiles ?? []).forEach((f) => form.append("templates", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/i2c-tool/generate`, { method: "POST", body: form });
  return handle<I2cToolResponse>(res);
}

export interface CombinedOptions {
  project: string;
  peripherals: string[];
  usbPattern?: string;
  kernel?: string;
  kernelBase?: string;
  templateFiles?: File[];
}

export async function combinedRun(workbookId: string, o: CombinedOptions): Promise<CombinedToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  o.peripherals.forEach((p) => form.append("peripherals", p));
  form.append("usb_pattern", o.usbPattern || "auto");
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  if (o.kernelBase && o.kernelBase.trim()) form.append("kernel_base", o.kernelBase.trim());
  (o.templateFiles ?? []).forEach((f) => form.append("templates", f));
  const res = await fetch(`${BASE}/workbook/${workbookId}/combined/generate`, { method: "POST", body: form });
  return handle<CombinedToolResponse>(res);
}

export async function genericPreviewRun(workbookId: string, project: string, aiDraft: boolean): Promise<GenericPreviewResponse> {
  const form = new FormData();
  form.append("project", project);
  form.append("ai_draft", String(aiDraft));
  const res = await fetch(`${BASE}/workbook/${workbookId}/generic-tool/generate`, { method: "POST", body: form });
  return handle<GenericPreviewResponse>(res);
}

export async function displayToolRun(workbookId: string, o: { project: string; aiCheck?: boolean; proposeProfile?: boolean; useProposal?: boolean; profileJson?: string; saveProfile?: boolean }): Promise<DisplayToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  form.append("ai_check", String(o.aiCheck ?? false));
  form.append("propose_profile", String(o.proposeProfile ?? false));
  form.append("use_proposal", String(o.useProposal ?? false));
  form.append("profile_json", o.profileJson ?? "");
  form.append("save_profile", String(o.saveProfile ?? false));
  const res = await fetch(`${BASE}/workbook/${workbookId}/display-tool/generate`, { method: "POST", body: form });
  return handle<DisplayToolResponse>(res);
}

export async function gpioToolRun(workbookId: string, o: { project: string; includePins?: string[]; excludePins?: string[]; aiRoles?: boolean; kernel?: string }): Promise<GpioToolResponse> {
  const form = new FormData();
  form.append("project", o.project);
  (o.includePins ?? []).forEach((v) => form.append("include_pins", v));
  (o.excludePins ?? []).forEach((v) => form.append("exclude_pins", v));
  form.append("ai_roles", String(o.aiRoles ?? false));
  if (o.kernel && o.kernel.trim()) form.append("kernel", o.kernel.trim());
  const res = await fetch(`${BASE}/workbook/${workbookId}/gpio-tool/generate`, { method: "POST", body: form });
  return handle<GpioToolResponse>(res);
}

export interface ProfileInspect {
  soc: string | null;
  rows: number;
  columns: { column: string; filled: number; samples: string[] }[];
  profile: Record<string, any>;
  proposal: { status: string; note?: string; profile?: Record<string, any>; dropped?: string[]; calls?: number } | null;
  check: { errors: string[]; warnings: string[]; matches: Record<string, number>; ok: boolean };
  unfamiliar: string[];
  confirmed: boolean;
}

export async function profileInspect(workbookId: string, project: string, profileJson = "", propose = false): Promise<ProfileInspect> {
  const form = new FormData();
  form.append("project", project);
  form.append("profile_json", profileJson);
  form.append("propose", String(propose));
  const res = await fetch(`${BASE}/workbook/${workbookId}/profile/inspect`, { method: "POST", body: form });
  return handle<ProfileInspect>(res);
}

export async function profileSave(workbookId: string, project: string, profileJson: string): Promise<{ saved: string }> {
  const form = new FormData();
  form.append("project", project);
  form.append("profile_json", profileJson);
  const res = await fetch(`${BASE}/workbook/${workbookId}/profile/save`, { method: "POST", body: form });
  return handle<{ saved: string }>(res);
}

export interface ReviewEdit { op: string; old: string; new: string; reason: string; accepted: boolean; why: string }
export interface ReviewEvidence {
  facts: { rows: number; nodes: number; pins: number; left: number };
  checks: { ok: boolean | null; label: string; detail: string }[];
  ai_checklist: { check: string; result: "ok" | "problem" | "unclear"; detail: string; disputed?: string }[];
  data_md: string; guide_md: string;
}
export interface ReviewFile { state?: "reviewed" | "no_rows" | "failed"; why?: string; evidence?: ReviewEvidence; name: string; python: string; ai_copy: string | null; edits: ReviewEdit[]; diff: string; marked: [string, string][]; accepted: number }
export interface ReviewResult { status: "ok" | "unavailable" | "nothing_found"; files: ReviewFile[]; notes: string[]; calls: number }

export async function aiReviewRun(workbookId: string, project: string, kind: string, note: string, useAi: boolean, files?: Record<string, string>): Promise<ReviewResult> {
  const form = new FormData();
  form.append("project", project); form.append("kind", kind); form.append("note", note); form.append("use_ai", String(useAi));
  if (files) form.append("files_json", JSON.stringify(files));
  return handle<ReviewResult>(await fetch(`${BASE}/workbook/${workbookId}/ai-review/run`, { method: "POST", body: form }));
}

export interface SelfTestResult { status: "ok" | "unavailable" | "nothing_found"; kind: string; file?: string; original?: string; broken?: string; result?: "caught" | "partly" | "missed"; edits?: ReviewEdit[]; notes: string[] }

export async function aiReviewSelfTest(workbookId: string, project: string, kind = ""): Promise<SelfTestResult> {
  const form = new FormData();
  form.append("project", project); form.append("kind", kind);
  return handle<SelfTestResult>(await fetch(`${BASE}/workbook/${workbookId}/ai-review/selftest`, { method: "POST", body: form }));
}
