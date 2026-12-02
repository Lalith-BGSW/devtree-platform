import { useRef } from "react";

interface Props {
  files: File[];
  onChange: (files: File[]) => void;
  accept?: string;
  label?: string;
}

/** A file chooser that adds to the list instead of replacing it, so files from different folders can be picked one at a time. */
export function FilePicker({ files, onChange, accept = ".dts,.dtsi", label = "Add file" }: Props) {
  const ref = useRef<HTMLInputElement>(null);

  function add(list: FileList | null) {
    if (!list?.length) return;
    const next = [...files];
    for (const f of Array.from(list)) {
      const i = next.findIndex((x) => x.name === f.name);
      if (i >= 0) next[i] = f; // same name: the newer pick replaces it
      else next.push(f);
    }
    onChange(next);
  }

  return (
    <div>
      <input
        ref={ref}
        type="file"
        accept={accept}
        multiple
        style={{ display: "none" }}
        onChange={(e) => { add(e.target.files); e.target.value = ""; }}
      />
      <div className="btn-row" style={{ marginTop: 0 }}>
        <button type="button" className="btn" onClick={() => ref.current?.click()}>{label}</button>
        {files.length > 0 && <button type="button" className="btn" onClick={() => onChange([])}>Clear all</button>}
      </div>
      {files.length > 0 && (
        <div style={{ marginTop: 6, display: "flex", flexDirection: "column", gap: 4 }}>
          {files.map((f, i) => (
            <div key={f.name} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12 }}>
              <span style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{f.name}</span>
              <button type="button" className="btn" onClick={() => onChange(files.filter((_, j) => j !== i))}>Remove</button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
