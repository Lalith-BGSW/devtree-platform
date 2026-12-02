import { useState } from "react";

/** useState that survives a page refresh (localStorage). Storage can be blocked or full, so every access is guarded. */
export function usePersisted<T>(name: string, init: T): [T, (v: T) => void] {
  const key = `devtree.flow.${name}`;
  const [v, setV] = useState<T>(() => {
    try {
      const raw = window.localStorage.getItem(key);
      return raw === null ? init : (JSON.parse(raw) as T);
    } catch {
      return init;
    }
  });
  const set = (x: T) => {
    setV(x);
    try { window.localStorage.setItem(key, JSON.stringify(x)); } catch { /* storage refused: the value still works until refresh */ }
  };
  return [v, set];
}

export function clearPersisted(names: string[]) {
  for (const n of names) {
    try { window.localStorage.removeItem(`devtree.flow.${n}`); } catch { /* ignore */ }
  }
}

/** [USB0] blocks of the values text: name and core_base address (when given), for matching against the files */
export function specControllers(spec: string): { name: string; addr: number | null }[] {
  const out: { name: string; addr: number | null }[] = [];
  for (const raw of spec.split("\n")) {
    const line = raw.split("#")[0].trim();
    const h = line.match(/^\[([^\]]+)\]$/);
    if (h) { out.push({ name: h[1].trim().toUpperCase(), addr: null }); continue; }
    const m = line.match(/^core_base\s*=\s*(0x[0-9a-fA-F]+|\d+)/);
    if (m && out.length) out[out.length - 1].addr = parseInt(m[1], m[1].toLowerCase().startsWith("0x") ? 16 : 10);
  }
  return out;
}

/** "USB0.DWC3" -> the number written in the values text (null for a "pdc N" value), so evidence can be kept only while the value is still the document's */
export function specValues(spec: string): Record<string, number | null> {
  const out: Record<string, number | null> = {};
  let ctrl = "";
  for (const raw of spec.split("\n")) {
    const line = raw.split("#")[0].trim();
    const h = line.match(/^\[([^\]]+)\]$/);
    if (h) { ctrl = h[1].trim().toUpperCase(); continue; }
    const m = line.match(/^([A-Za-z0-9_\-]+)\s*=\s*(.+)$/);
    if (!m || !ctrl) continue;
    const first = m[2].split(",")[0].trim();
    const n = first.match(/^(0x[0-9a-fA-F]+|\d+)$/);
    out[`${ctrl}.${m[1].toUpperCase()}`] = n ? parseInt(n[1], n[1].toLowerCase().startsWith("0x") ? 16 : 10) : null;
  }
  return out;
}
