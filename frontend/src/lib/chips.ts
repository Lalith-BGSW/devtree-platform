import type { RefDoc } from "../api/client";

const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]/g, "");

/** The chips (document sets) the given documents are about, each spelled once, in order. A document's chip is a guess the person can edit. */
export function docSets(docs: RefDoc[]): string[] {
  const seen = new Map<string, string>();
  for (const d of docs) {
    const s = (d.set ?? "").trim();
    if (s && !seen.has(norm(s))) seen.set(norm(s), s);
  }
  return Array.from(seen.values());
}

export const inSet = (d: RefDoc, set: string) => norm(d.set ?? "") === norm(set);

/** A soft warning when none of the base files' paths mention the chip the documents are about. Names can differ for good reasons, so this only asks for a look. */
export function chipMismatch(set: string, files: string[]): string | null {
  if (!set || files.length === 0) return null;
  const n = norm(set);
  if (n.length < 4 || files.some((f) => norm(f).includes(n))) return null;
  return `Your documents are for ${set}, but none of the base file names mention it (for example ${files[0]}). If these files are for another chip, the values will not fit; check they belong together.`;
}
