import { useMemo, useState } from "react";
import type { QnxCheckItem } from "../api/client";

interface Props {
  base?: string;
  reached: string[];
  edges: [string, string][];
  missing: { file: string; include: string }[];
  items: QnxCheckItem[];
  changed: string[];
  tags?: Record<string, string[]>;      // extra badges per file, e.g. controllers found there before any check
}

/** The base file and every file it includes, as a tree. Each file shows which components were checked in it. */
export function LinkedFilesTree({ reached, edges, missing, items, changed, tags }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  const [onlyChecked, setOnlyChecked] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  const kids = useMemo(() => {
    const m = new Map<string, string[]>();
    edges.forEach(([a, b]) => m.set(a, [...(m.get(a) ?? []), b]));
    return m;
  }, [edges]);
  const miss = useMemo(() => {
    const m = new Map<string, string[]>();
    missing.forEach((x) => m.set(x.file, [...(m.get(x.file) ?? []), x.include]));
    return m;
  }, [missing]);
  const perFile = useMemo(() => {
    const m = new Map<string, Map<string, QnxCheckItem[]>>();
    items.forEach((it) => {
      if (!it.file) return;
      const comp = it.component || "Checked";
      const f = m.get(it.file) ?? new Map<string, QnxCheckItem[]>();
      f.set(comp, [...(f.get(comp) ?? []), it]);
      m.set(it.file, f);
    });
    return m;
  }, [items]);

  // a file stays visible in "only checked" mode when it, or something below it, has checked items or is missing
  const keep = useMemo(() => {
    const memo = new Map<string, boolean>();
    const walk = (f: string, seen: Set<string>): boolean => {
      if (memo.has(f)) return memo.get(f)!;
      if (seen.has(f)) return false;
      seen.add(f);
      let k = perFile.has(f) || miss.has(f) || !!tags?.[f]?.length;
      for (const c of kids.get(f) ?? []) k = walk(c, seen) || k;
      memo.set(f, k);
      return k;
    };
    reached.forEach((f) => walk(f, new Set()));
    return memo;
  }, [reached, kids, perFile, miss]);

  if (reached.length === 0) return null;
  const shown = new Set<string>();

  function row(f: string, depth: number): JSX.Element | null {
    if (onlyChecked && !keep.get(f)) return null;
    const again = shown.has(f);
    shown.add(f);
    const comps = perFile.get(f);
    const children = again ? [] : kids.get(f) ?? [];
    const isCollapsed = collapsed.has(f);
    return (
      <div key={f + depth}>
        <div style={{ paddingLeft: depth * 18, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", lineHeight: 2 }}>
          {children.length > 0 || miss.has(f) ? (
            <button className="btn btn-small" style={{ padding: "0 6px" }} aria-label={isCollapsed ? "Expand" : "Collapse"}
              onClick={() => { const n = new Set(collapsed); isCollapsed ? n.delete(f) : n.add(f); setCollapsed(n); }}>{isCollapsed ? "+" : "−"}</button>
          ) : <span style={{ width: 24 }} />}
          <span role="button" tabIndex={0} style={{ cursor: "pointer", fontFamily: "var(--font-mono, monospace)", fontSize: 13, fontWeight: depth === 0 ? 600 : 400, overflowWrap: "anywhere" }}
            onClick={() => setOpen(open === f ? null : f)} onKeyDown={(e) => e.key === "Enter" && setOpen(open === f ? null : f)}>
            {f.split("/").pop()}
          </span>
          {again && <span className="muted small">(shown above)</span>}
          {comps && Array.from(comps.entries()).map(([c, its]) => (
            <span key={c} style={{ fontSize: 12, padding: "1px 8px", borderRadius: 6, background: "var(--bg-tint, #e6f2ec)", color: "var(--accent)" }}>{c} {its.length}</span>
          ))}
          {(tags?.[f] ?? []).map((t) => (
            <span key={t} style={{ fontSize: 12, padding: "1px 8px", borderRadius: 6, background: "var(--bg-tint, #e6f2ec)", color: "var(--accent)" }}>{t}</span>
          ))}
          {changed.includes(f) && <span style={{ fontSize: 12, padding: "1px 8px", borderRadius: 6, background: "#fdf0d5", color: "#7a5200" }}>changed</span>}
        </div>
        {open === f && (
          <div style={{ marginLeft: depth * 18 + 32, marginBottom: 6, padding: "8px 12px", background: "var(--bg-neutral, #f1f3f2)", borderRadius: 8, fontSize: 13 }}>
            <div className="muted small" style={{ overflowWrap: "anywhere" }}>{f}</div>
            {!comps && <div>Followed from its parent. Nothing was checked in this file.</div>}
            {comps && Array.from(comps.entries()).map(([c, its]) => (
              <div key={c}>{c}: {["ok", "wrong", "missing", "decision", "extra"].map((s) => [s, its.filter((i) => i.status === s).length] as const).filter(([, n]) => n > 0).map(([s, n]) => `${n} ${s}`).join(", ")}</div>
            ))}
          </div>
        )}
        {!isCollapsed && children.map((c) => row(c, depth + 1))}
        {!isCollapsed && (miss.get(f) ?? []).map((inc) => (
          <div key={f + inc} style={{ paddingLeft: (depth + 1) * 18 + 32, lineHeight: 2, fontFamily: "var(--font-mono, monospace)", fontSize: 13, color: "var(--error, #b3261e)" }}>
            {inc} <span style={{ fontFamily: "inherit", fontSize: 12, padding: "1px 8px", borderRadius: 6, background: "#fbe4e2" }}>file not found</span>
          </div>
        ))}
      </div>
    );
  }

  return (
    <div style={{ marginTop: 16 }}>
      <h3 className="sub-title" style={{ marginBottom: 4 }}>Linked files from the base</h3>
      <p className="muted small" style={{ margin: "0 0 8px" }}>{reached.length} found, {missing.length} not found. Click a file to see what was checked in it.</p>
      <label style={{ display: "flex", gap: 6, fontSize: 13, marginBottom: 6 }}>
        <input type="checkbox" checked={onlyChecked} onChange={(e) => setOnlyChecked(e.target.checked)} /> Show only files with checked items
      </label>
      <div style={{ border: "1px solid var(--line)", borderRadius: 8, padding: "6px 10px", overflowX: "auto" }}>{row(reached[0], 0)}</div>
    </div>
  );
}
