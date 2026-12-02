// One word for how far an output can be trusted, decided from the files themselves - never from a project name.
export type Trust = "verified" | "preview" | "ai" | "nothing";

export const TRUST_LABEL: Record<Trust, string> = {
  verified: "Verified",
  preview: "Unverified preview",
  ai: "AI draft",
  nothing: "Nothing found",
};

export const TRUST_HINT: Record<Trust, string> = {
  verified: "Written from the SoC's pin table and re-read independently.",
  preview: "Standard layout, but this SoC has no pin table in the tool: check names and function values against your BSP.",
  ai: "Drafted by the AI from the raw rows, then audited by Python. Review every line.",
  nothing: "No related rows in this workbook, so nothing was written.",
};

interface F { role?: string; text?: string }

export function trustOf(files: F[] | undefined | null): Trust {
  const fs = (files ?? []).filter((f) => (f.text ?? "").trim().length > 0);
  if (!fs.length) return "nothing";
  if (fs.some((f) => f.role === "ai_draft")) return "ai";
  if (fs.some((f) => /UNVERIFIED/.test(f.text ?? ""))) return "preview";
  return "verified";
}

export function TrustBadge({ trust, detail }: { trust: Trust; detail?: string }) {
  return (
    <span className={`trust trust-${trust}`} title={TRUST_HINT[trust]}>
      {TRUST_LABEL[trust]}{detail ? ` · ${detail}` : ""}
    </span>
  );
}
