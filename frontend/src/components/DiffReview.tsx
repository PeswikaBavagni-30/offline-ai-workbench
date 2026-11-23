import { DiffEditor } from "@monaco-editor/react";
import { Check, FileMinus2, FilePen, FilePlus2, GitCompare, X } from "lucide-react";
import { useState } from "react";
import { EDITOR_OPTIONS, EDITOR_THEME, defineEditorTheme } from "../lib/monaco";
import { monacoLanguage } from "../lib/project";
import type { PendingChange, ProjectFiles } from "../types";
import { Button, IconButton, Pill } from "./ui";

type Entry = { path: string; kind: "new" | "modified" | "deleted" };

/** Side-by-side review of an AI-proposed multi-file change. Nothing is applied until "Accept". */
export function DiffReview({
  change,
  current,
  onAccept,
  onReject,
}: {
  change: PendingChange;
  current: ProjectFiles;
  onAccept: () => void;
  onReject: () => void;
}) {
  const entries: Entry[] = [
    ...Object.keys(change.files)
      .filter((path) => current[path] !== change.files[path])
      .map((path): Entry => ({ path, kind: path in current ? "modified" : "new" })),
    ...(change.deleted ?? []).filter((path) => path in current).map((path): Entry => ({ path, kind: "deleted" })),
  ].sort((a, b) => a.path.localeCompare(b.path));
  const [active, setActive] = useState(entries[0]?.path ?? "");
  const selected = entries.find((e) => e.path === active) ?? entries[0];
  const icons = { new: FilePlus2, modified: FilePen, deleted: FileMinus2 };
  const tones = { new: "success", modified: "warning", deleted: "danger" } as const;

  return (
    <div className="modal-backdrop" onClick={onReject}>
      <div className="modal modal-wide" role="dialog" aria-modal onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="modal-title">
            <GitCompare size={18} />
            <div>
              <h2>Review AI changes</h2>
              <p>
                {change.title} · {entries.length} file{entries.length === 1 ? "" : "s"}
              </p>
            </div>
          </div>
          <IconButton icon={X} label="Close" onClick={onReject} />
        </div>

        <div className="diff-layout">
          <ul className="diff-files">
            {entries.map((entry) => {
              const Icon = icons[entry.kind];
              return (
                <li key={entry.path}>
                  <button className={selected?.path === entry.path ? "active" : ""} onClick={() => setActive(entry.path)}>
                    <Icon size={14} className={`tone-${tones[entry.kind]}`} />
                    <span>{entry.path}</span>
                    <Pill tone={tones[entry.kind]}>{entry.kind}</Pill>
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="diff-main">
            <div className="diff-legend">
              <span>Current</span>
              <span>Proposed</span>
            </div>
            <div className="diff-shell">
              {selected && (
                <DiffEditor
                  key={selected.path}
                  height="56vh"
                  // Avoid Monaco's "TextModel got disposed" error when the dialog closes.
                  keepCurrentOriginalModel
                  keepCurrentModifiedModel
                  language={monacoLanguage(selected.path)}
                  original={current[selected.path] ?? ""}
                  modified={selected.kind === "deleted" ? "" : change.files[selected.path] ?? ""}
                  theme={EDITOR_THEME}
                  beforeMount={defineEditorTheme}
                  options={{ ...EDITOR_OPTIONS, readOnly: true, renderSideBySide: true }}
                />
              )}
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <Button variant="ghost" icon={X} onClick={onReject} id="reject-change-btn">
            Reject
          </Button>
          <Button variant="primary" icon={Check} onClick={onAccept} id="accept-change-btn">
            Accept {entries.length > 1 ? `all ${entries.length} files` : "change"}
          </Button>
        </div>
      </div>
    </div>
  );
}

