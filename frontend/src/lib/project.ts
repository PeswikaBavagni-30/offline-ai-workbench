import type { Language, PendingChange, ProjectFiles, Workspace } from "../types";

export const LANGUAGES: Record<
  Language,
  { label: string; extensions: string[]; entry: string; test: string; framework: string; monaco: string; starter: string }
> = {
  python: {
    label: "Python",
    extensions: [".py"],
    entry: "main.py",
    test: "test_main.py",
    framework: "pytest",
    monaco: "python",
    starter: 'def main() -> None:\n    print("Hello from Python!")\n\n\nif __name__ == "__main__":\n    main()\n',
  },
  javascript: {
    label: "JavaScript",
    extensions: [".js", ".cjs", ".mjs"],
    entry: "main.js",
    test: "main.test.js",
    framework: "node:test",
    monaco: "javascript",
    starter: 'function main() {\n  console.log("Hello from Node.js!");\n}\n\nmain();\n',
  },
  java: {
    label: "Java",
    extensions: [".java"],
    entry: "Main.java",
    test: "MainTest.java",
    framework: "JUnit 5",
    monaco: "java",
    starter: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello from Java!");\n    }\n}\n',
  },
};

export const LANGUAGE_IDS = Object.keys(LANGUAGES) as Language[];

const basename = (path: string) => path.split("/").pop() ?? path;

export function isCodeFile(path: string, language: Language): boolean {
  return LANGUAGES[language].extensions.some((ext) => path.toLowerCase().endsWith(ext));
}

/** Mirrors backend/languages.py: each ecosystem's test-file naming rules. */
export function isTestFile(path: string, language: Language): boolean {
  if (!isCodeFile(path, language)) return false;
  const name = basename(path);
  const dirs = path.split("/").slice(0, -1);
  if (language === "python") {
    return name.startsWith("test_") || name.endsWith("_test.py") || name === "tests.py" || name === "conftest.py" || dirs.includes("tests");
  }
  if (language === "javascript") {
    return /\.(test|spec)\.[cm]?js$/.test(name) || dirs.some((d) => ["test", "tests", "__tests__"].includes(d));
  }
  return name.endsWith("Test.java") || name.endsWith("Tests.java") || `/${path}`.includes("/src/test/");
}

export function sourceFiles(ws: Pick<Workspace, "files" | "language">): string[] {
  return Object.keys(ws.files).filter((p) => isCodeFile(p, ws.language) && !isTestFile(p, ws.language)).sort();
}

export function testFiles(ws: Pick<Workspace, "files" | "language">): string[] {
  return Object.keys(ws.files).filter((p) => isTestFile(p, ws.language)).sort();
}

export function hasCode(ws: Pick<Workspace, "files">): boolean {
  return Object.values(ws.files).some((content) => content.trim());
}

export function totalLines(files: ProjectFiles, paths: string[] = Object.keys(files)): number {
  return paths.reduce((sum, p) => sum + (files[p] ? files[p].split("\n").length : 0), 0);
}

/** The project as sent to every backend endpoint. */
export function payload(ws: Pick<Workspace, "files" | "language" | "entry">) {
  return { files: ws.files, language: ws.language, entry: ws.entry };
}

export function monacoLanguage(path: string): string {
  const lower = path.toLowerCase();
  if (lower.endsWith(".py")) return "python";
  if (/\.[cm]?js$/.test(lower)) return "javascript";
  if (lower.endsWith(".java")) return "java";
  if (lower.endsWith(".json")) return "json";
  if (lower.endsWith(".md")) return "markdown";
  return "plaintext";
}

const PATH_PART = /^[A-Za-z0-9_][A-Za-z0-9_.-]*$/;

/** Same rules as backend/executor.py normalize_path; returns an error message or "". */
export function pathError(path: string, existing: ProjectFiles, current?: string): string {
  const clean = path.trim();
  const parts = clean.split("/");
  if (!clean) return "Enter a file name.";
  if (clean.startsWith("/") || parts.some((p) => !PATH_PART.test(p))) {
    return "Use letters, numbers, '_', '-' and '.', with '/' for folders (no spaces).";
  }
  if (["project.json", "requirements.md", "traceability.md", "analysis.md", "documentation.md"].includes(clean)) {
    return "That name is reserved by the workbench.";
  }
  if (clean !== current && clean in existing) return "A file with that name already exists.";
  if (Object.keys(existing).some((p) => p.startsWith(`${clean}/`))) return "A folder with that name already exists.";
  return "";
}

/** Apply an AI change set to a file map. */
export function applyChange(files: ProjectFiles, changed: ProjectFiles, deleted: string[] = []): ProjectFiles {
  const next = { ...files };
  for (const path of deleted) delete next[path];
  return { ...next, ...changed };
}

/** Pick a sensible entry file after files changed. */
export function pickEntry(files: ProjectFiles, language: Language, preferred: string): string {
  if (preferred in files) return preferred;
  if (LANGUAGES[language].entry in files) return LANGUAGES[language].entry;
  return sourceFiles({ files, language })[0] ?? LANGUAGES[language].entry;
}

/** Number of files a change would really touch (used to skip no-op reviews). */
export function changedFileCount(change: PendingChange, current: ProjectFiles): number {
  return (
    Object.keys(change.files).filter((p) => current[p] !== change.files[p]).length +
    (change.deleted ?? []).filter((p) => p in current).length
  );
}

/** URL path for a project ID ("name" or "owner/name"), each part encoded. */
export function projectPath(id: string): string {
  return id.split("/").map(encodeURIComponent).join("/");
}
