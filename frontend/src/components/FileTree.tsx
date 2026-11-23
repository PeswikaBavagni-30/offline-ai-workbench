import {
  ChevronDown,
  ChevronRight,
  FilePlus2,
  FileCode2,
  FileText,
  FlaskConical,
  Folder,
  Pencil,
  Play,
  Trash2,
} from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { isCodeFile, isTestFile, pathError } from "../lib/project";
import type { Language, ProjectFiles } from "../types";
import { IconButton } from "./ui";

type Node = { name: string; path: string; dirs: Map<string, Node>; files: string[] };

function buildTree(paths: string[]): Node {
  const root: Node = { name: "", path: "", dirs: new Map(), files: [] };
  for (const path of [...paths].sort()) {
    const parts = path.split("/");
    let node = root;
    parts.slice(0, -1).forEach((part, i) => {
      if (!node.dirs.has(part)) {
        node.dirs.set(part, { name: part, path: parts.slice(0, i + 1).join("/"), dirs: new Map(), files: [] });
      }
      node = node.dirs.get(part)!;
    });
    node.files.push(path);
  }
  return root;
}

function PathInput({
  initial,
  files,
  current,
  onSubmit,
  onCancel,
  depth,
}: {
  initial: string;
  files: ProjectFiles;
  current?: string;
  onSubmit: (path: string) => void;
  onCancel: () => void;
  depth: number;
}) {
  const [value, setValue] = useState(initial);
  const error = value.trim() === current ? "" : pathError(value, files, current);
  return (
    <div className="tree-input" style={{ paddingLeft: 10 + depth * 14 }}>
      <input
        autoFocus
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onFocus={(e) => {
          const dot = e.target.value.lastIndexOf(".");
          e.target.setSelectionRange(e.target.value.lastIndexOf("/") + 1, dot > 0 ? dot : e.target.value.length);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !error) onSubmit(value.trim());
          if (e.key === "Escape") onCancel();
        }}
        onBlur={onCancel}
        aria-invalid={!!error}
        placeholder="folder/name.ext"
      />
      {error && <div className="tree-input-error">{error}</div>}
    </div>
  );
}

export function FileTree({
  files,
  language,
  entry,
  active,
  readOnly,
  onOpen,
  onCreate,
  onRename,
  onDelete,
  onSetEntry,
}: {
  files: ProjectFiles;
  language: Language;
  entry: string;
  active: string;
  readOnly?: boolean;
  onOpen: (path: string) => void;
  onCreate: (path: string) => void;
  onRename: (from: string, to: string) => void;
  onDelete: (path: string) => void;
  onSetEntry: (path: string) => void;
}) {
  const tree = useMemo(() => buildTree(Object.keys(files)), [files]);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);

  function toggle(path: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  function renderFile(path: string, depth: number): ReactNode {
    const name = path.split("/").pop()!;
    if (renaming === path) {
      return (
        <PathInput
          key={path}
          initial={path}
          current={path}
          files={files}
          depth={depth}
          onCancel={() => setRenaming(null)}
          onSubmit={(next) => {
            setRenaming(null);
            if (next !== path) onRename(path, next);
          }}
        />
      );
    }
    const test = isTestFile(path, language);
    const code = isCodeFile(path, language);
    const Icon = test ? FlaskConical : code ? FileCode2 : FileText;
    return (
      <div
        key={path}
        className={`tree-row tree-file ${active === path ? "active" : ""}`}
        style={{ paddingLeft: 10 + depth * 14 }}
        onClick={() => onOpen(path)}
        data-path={path}
      >
        <Icon size={14} className={test ? "tone-success" : code ? "tone-accent" : "muted"} />
        <span className="tree-name">{name}</span>
        {path === entry && (
          <span className="tree-badge" title="Entry file (runs with ▶ Run)">
            <Play size={10} />
          </span>
        )}
        {!readOnly && (
          <span className="tree-actions" onClick={(e) => e.stopPropagation()}>
            {code && !test && path !== entry && (
              <IconButton icon={Play} label="Set as entry file" onClick={() => onSetEntry(path)} />
            )}
            <IconButton icon={Pencil} label="Rename / move" onClick={() => setRenaming(path)} />
            <IconButton icon={Trash2} label="Delete" onClick={() => onDelete(path)} />
          </span>
        )}
      </div>
    );
  }

  function renderDir(node: Node, depth: number): ReactNode {
    const isCollapsed = collapsed.has(node.path);
    return (
      <div key={node.path}>
        <div className="tree-row tree-dir" style={{ paddingLeft: 10 + depth * 14 }} onClick={() => toggle(node.path)}>
          {isCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
          <Folder size={14} className="tone-warning" />
          <span className="tree-name">{node.name}</span>
        </div>
        {!isCollapsed && renderChildren(node, depth + 1)}
      </div>
    );
  }

  function renderChildren(node: Node, depth: number): ReactNode[] {
    return [
      ...[...node.dirs.values()].sort((a, b) => a.name.localeCompare(b.name)).map((d) => renderDir(d, depth)),
      ...node.files.map((f) => renderFile(f, depth)),
    ];
  }

  return (
    <div className="file-tree">
      <div className="tree-header">
        <span>Files</span>
        {!readOnly && <IconButton icon={FilePlus2} label="New file" onClick={() => setCreating(true)} id="new-file-btn" />}
      </div>
      <div className="tree-body">
        {creating && (
          <PathInput
            initial=""
            files={files}
            depth={0}
            onCancel={() => setCreating(false)}
            onSubmit={(path) => {
              setCreating(false);
              onCreate(path);
            }}
          />
        )}
        {Object.keys(files).length === 0 && !creating ? (
          <p className="muted small tree-empty">No files yet.</p>
        ) : (
          renderChildren(tree, 0)
        )}
      </div>
    </div>
  );
}
