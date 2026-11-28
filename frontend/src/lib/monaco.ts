/**
 * Bundle Monaco locally. By default @monaco-editor/react downloads the editor
 * from a CDN, which breaks the app when there is no internet connection.
 */
import { loader, type Monaco } from "@monaco-editor/react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import "monaco-editor/esm/vs/basic-languages/javascript/javascript.contribution";
import "monaco-editor/esm/vs/basic-languages/java/java.contribution";
import "monaco-editor/esm/vs/basic-languages/markdown/markdown.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";

self.MonacoEnvironment = {
  getWorker: () => new EditorWorker(),
};

loader.config({ monaco });

export const EDITOR_THEME = "workbench-dark";

export function defineEditorTheme(instance: Monaco): void {
  instance.editor.defineTheme(EDITOR_THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "6b7394", fontStyle: "italic" },
      { token: "keyword", foreground: "c4a7ff" },
      { token: "string", foreground: "7ee2b8" },
      { token: "number", foreground: "f9c97c" },
    ],
    colors: {
      "editor.background": "#070908",
      "editor.lineHighlightBackground": "#0f1311",
      "editorLineNumber.foreground": "#2f3a33",
      "editorLineNumber.activeForeground": "#39ff88",
      "editorGutter.background": "#070908",
      "editor.selectionBackground": "#39ff8833",
      "diffEditor.insertedTextBackground": "#34d39926",
      "diffEditor.removedTextBackground": "#f8717126",
    },
  });
}

export const EDITOR_OPTIONS = {
  minimap: { enabled: false },
  automaticLayout: true,
  fontSize: 14,
  fontFamily: "'JetBrains Mono', 'Cascadia Code', 'Fira Code', ui-monospace, Consolas, monospace",
  fontLigatures: true,
  scrollBeyondLastLine: false,
  padding: { top: 14, bottom: 14 },
  smoothScrolling: true,
  renderLineHighlight: "all" as const,
  roundedSelection: true,
};
