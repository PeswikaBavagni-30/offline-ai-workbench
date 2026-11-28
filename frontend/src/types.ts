export type ViewId =
  | "home"
  | "build"
  | "code"
  | "tests"
  | "debugger"
  | "requirements"
  | "quality"
  | "git"
  | "report";

export type Language = "python" | "javascript" | "java";
export type Role = "owner" | "editor" | "viewer";
export type ProjectFiles = Record<string, string>;

export type TestResults = {
  output: string;
  error: string;
  returncode: number;
  passed: number;
  failed: number;
  errors: number;
  execution_time: number;
  coverage_percent?: number | null;
  security_blocked?: boolean;
  sandbox?: string;
};

export type ProjectReport = {
  tests_passed: number;
  tests_total: number;
  pass_rate_percent: number | null;
  coverage_percent: number | null;
  security_warnings: number;
  quality_issues: number;
  metrics_from_ai: boolean;
  requirements_covered: number;
  requirements_partial: number;
  requirements_total: number;
  documentation_generated: boolean;
  summary: string;
  notes: string[];
  generated_at?: string;
};

export type Workspace = {
  /** Saved project's ID ("name", or "owner/name" in accounts mode); null until saved. */
  projectId: string | null;
  projectName: string;
  language: Language;
  files: ProjectFiles;
  entry: string;
  activeFile: string;
  requirements: string;
  traceability: string;
  analysis: string;
  documentation: string;
  srsFilename: string;
  output: string;
  outputMeta: { returncode: number; time: number; sandbox?: string } | null;
  testResults: TestResults | null;
  report: ProjectReport | null;
  /** Revision the project had when it was opened/saved (for conflict detection). */
  revision: number | null;
  role: Role;
  owner: string | null;
};

export const EMPTY_WORKSPACE: Workspace = {
  projectId: null,
  projectName: "",
  language: "python",
  files: {},
  entry: "main.py",
  activeFile: "",
  requirements: "",
  traceability: "",
  analysis: "",
  documentation: "",
  srsFilename: "",
  output: "",
  outputMeta: null,
  testResults: null,
  report: null,
  revision: null,
  role: "owner",
  owner: null,
};

export type ProjectSummary = { id: string; name: string; role: Role; owner: string | null; shared: boolean };

export type GitStatus = {
  is_repo: boolean;
  branch: string;
  modified: string[];
  untracked: string[];
  staged: string[];
  commits_count: number;
  message?: string;
};

export type LanguageSupport = { label: string; run: boolean; test: boolean };

export type Health = {
  state: "checking" | "ready" | "degraded" | "unreachable";
  detail: string;
  models: string[];
  missing: string[];
  authRequired: boolean;
  authMode: "none" | "accounts";
  codeExecution: boolean;
  sandboxMode: "process" | "container";
  sandboxReachable: boolean;
  sandboxRuntime: string;
  languages: Partial<Record<Language, LanguageSupport>>;
};

export type User = { id: number; username: string; is_admin: boolean };

/** A change proposed by the AI, reviewed in a diff before it is applied. */
export type PendingChange = {
  title: string;
  /** New or changed files (complete contents). */
  files: ProjectFiles;
  deleted?: string[];
};

export type ToastKind = "success" | "error" | "info";
