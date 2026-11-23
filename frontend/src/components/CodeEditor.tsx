import Editor from "@monaco-editor/react";
import type { ReactNode } from "react";
import { EDITOR_OPTIONS, EDITOR_THEME, defineEditorTheme } from "../lib/monaco";
import { lineCount } from "../lib/metrics";
import { monacoLanguage } from "../lib/project";

const LANGUAGE_LABEL: Record<string, string> = {
  python: "Python",
  javascript: "JavaScript",
  java: "Java",
  markdown: "Markdown",
  json: "JSON",
  plaintext: "Text",
};

export function CodeEditor({
  filename,
  value,
  onChange,
  height = 460,
  badge,
  actions,
  readOnly = false,
}: {
  filename: string;
  value: string;
  onChange: (value: string) => void;
  height?: number | string;
  badge?: string;
  actions?: ReactNode;
  readOnly?: boolean;
}) {
  const language = monacoLanguage(filename);
  return (
    <div className="editor-shell">
      <div className="editor-bar">
        <div className="editor-dots" aria-hidden>
          <span />
          <span />
          <span />
        </div>
        <span className="editor-file">{filename || "untitled"}</span>
        <span className="editor-meta">
          {badge ?? LANGUAGE_LABEL[language]} · {lineCount(value)} lines{readOnly ? " · read-only" : ""}
        </span>
        <div className="editor-actions">{actions}</div>
      </div>
      <Editor
        height={height}
        path={filename || "untitled"}
        language={language}
        value={value}
        onChange={(next) => onChange(next ?? "")}
        theme={EDITOR_THEME}
        beforeMount={defineEditorTheme}
        options={{ ...EDITOR_OPTIONS, readOnly }}
      />
    </div>
  );
}
