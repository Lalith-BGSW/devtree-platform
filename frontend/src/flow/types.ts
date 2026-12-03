import type { DtsTree, QnxCheckResponse, RefDoc, RefItem } from "../api/client";
import type { ProjectSummary, WorkbookAnalysis } from "../types";

export type Env = "linux" | "qnx";
export interface Picked { file: File; path: string; use: boolean }
export interface Choice { mode: "suggested" | "file" | "new"; file: string; name: string }

export interface AiSummary { status: string; python: string; text: string; note?: string }

/** everything the five steps share */
export interface FlowCtx {
  env: Env;
  spec: string; setSpec: (v: string) => void;
  pdc: string; setPdc: (v: string) => void;
  guest: string; setGuest: (v: string) => void;
  picked: Picked[]; setPicked: (p: Picked[]) => void;
  base: string; setBase: (b: string) => void;
  aliases: Record<string, string>; setAliases: (a: Record<string, string>) => void;
  tree: DtsTree | null; setTree: (t: DtsTree | null) => void;
  res: QnxCheckResponse | null; setRes: (r: QnxCheckResponse | null) => void;
  placement: Record<string, string>; setPlacement: (p: Record<string, string>) => void;
  summary: AiSummary | null; setSummary: (s: AiSummary | null) => void;
  analysis: WorkbookAnalysis | null; setAnalysis: (a: WorkbookAnalysis | null) => void;
  projects: ProjectSummary[]; setProjects: (p: ProjectSummary[]) => void;
  refDocs: RefDoc[]; setRefDocs: (d: RefDoc[]) => void;                       // reference documents added for the component
  refNotes: string[]; setRefNotes: (n: string[]) => void;   // what the last read of the documents could not cover
  evidence: Record<string, RefItem>; setEvidence: (e: Record<string, RefItem>) => void;   // item id -> where the value was read
  go: (step: number) => void;
}
