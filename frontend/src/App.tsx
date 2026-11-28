import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./lib/monaco";
import "./App.css";
import { DiffReview } from "./components/DiffReview";
import { LoginScreen } from "./components/LoginScreen";
import { SettingsModal } from "./components/SettingsModal";
import { ShareDialog } from "./components/ShareDialog";
import { Sidebar } from "./components/Sidebar";
import { StatusPanel } from "./components/StatusPanel";
import { Toasts, type Toast } from "./components/Toasts";
import { TopBar } from "./components/TopBar";
import {
  UNAUTHORIZED_EVENT,
  apiFetch,
  errorText,
  postJson,
} from "./lib/api";
import { applyChange, changedFileCount, hasCode, payload, pickEntry, projectPath } from "./lib/project";
import { WorkbenchContext, type WorkbenchApi } from "./lib/workbench";
import {
  EMPTY_WORKSPACE,
  type GitStatus,
  type Health,
  type Language,
  type PendingChange,
  type ProjectSummary,
  type ToastKind,
  type User,
  type ViewId,
  type Workspace,
} from "./types";
import { AutoBuildView } from "./views/AutoBuildView";
import { CodeView } from "./views/CodeView";
import { HomeView } from "./views/HomeView";
import { DebugView } from "./views/DebugView";
import { GitView } from "./views/GitView";
import { QualityView } from "./views/QualityView";
import { ReportView } from "./views/ReportView";
import { RequirementsView } from "./views/RequirementsView";
import { TestsView } from "./views/TestsView";

const VIEWS: Record<ViewId, () => React.JSX.Element> = {
  home: HomeView,
  build: AutoBuildView,
  code: CodeView,
  tests: TestsView,
  debugger: DebugView,
  requirements: RequirementsView,
  quality: QualityView,
  git: GitView,
  report: ReportView,
};

const INITIAL_HEALTH: Health = {
  state: "checking",
  detail: "",
  models: [],
  missing: [],
  authRequired: false,
  authMode: "none",
  codeExecution: true,
  sandboxMode: "process",
  sandboxReachable: true,
  sandboxRuntime: "",
  languages: {},
};

function confirmAction(message: string): boolean {
  const hooks = window as unknown as Record<string, unknown>;
  return hooks.__FORCE_CONFIRM__ ? true : window.confirm(message);
}

type AuthState = "checking" | "signed-out" | "ready";

export default function App() {
  const [ws, setWs] = useState<Workspace>(EMPTY_WORKSPACE);
  const [view, setView] = useState<ViewId>("home");
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [pending, setPending] = useState<PendingChange | null>(null);
  const [health, setHealth] = useState<Health>(INITIAL_HEALTH);
  const [showSettings, setShowSettings] = useState(false);
  const [shareTarget, setShareTarget] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [projectBusy, setProjectBusy] = useState(false);
  const [git, setGit] = useState<GitStatus | null>(null);
  const [fullAnalysisRunning, setFullAnalysisRunning] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [authState, setAuthState] = useState<AuthState>("checking");
  const toastId = useRef(0);

  const update = useCallback((patch: Partial<Workspace>) => setWs((prev) => ({ ...prev, ...patch })), []);
  const setFile = useCallback(
    (path: string, content: string) => setWs((prev) => ({ ...prev, files: { ...prev.files, [path]: content } })),
    [],
  );

  const notify = useCallback((message: string, kind: ToastKind = "info") => {
    const id = ++toastId.current;
    setToasts((prev) => [...prev.slice(-3), { id, message, kind }]);
    window.setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), kind === "error" ? 8000 : 4500);
  }, []);

  const refreshHealth = useCallback(async () => {
    setHealth((prev) => ({ ...prev, state: "checking" }));
    try {
      const data = await apiFetch("/health");
      const missing: string[] = data.missing_models || [];
      const connected = data.ollama === "connected";
      const security = data.security ?? {};
      setHealth({
        state: connected && !missing.length && security.sandbox_reachable !== false ? "ready" : "degraded",
        detail: !connected
          ? `Ollama: ${data.ollama}`
          : missing.length
            ? `Missing models: ${missing.join(", ")}`
            : security.sandbox_reachable === false
              ? "The code sandbox container is unreachable"
              : "",
        models: data.models || [],
        missing,
        authRequired: !!data.auth_required,
        authMode: data.auth_mode === "accounts" ? "accounts" : "none",
        codeExecution: security.code_execution_enabled ?? true,
        sandboxMode: security.sandbox_mode === "container" ? "container" : "process",
        sandboxReachable: security.sandbox_reachable !== false,
        sandboxRuntime: security.sandbox_runtime || "",
        languages: data.languages || {},
      });
      return data.auth_mode;
    } catch (error) {
      setHealth({ ...INITIAL_HEALTH, state: "unreachable", detail: errorText(error) });
      return undefined;
    }
  }, []);

  const refreshProjects = useCallback(async () => {
    try {
      const data = await apiFetch("/projects");
      setProjects(
        data.details ??
          (data.projects || []).map((id: string) => ({ id, name: id, role: "owner", owner: null, shared: false })),
      );
    } catch {
      setProjects([]);
    }
  }, []);

  const refreshGit = useCallback(
    async (name?: string) => {
      const project = (name ?? ws.projectId ?? "").trim();
      if (!project || authState !== "ready") {
        setGit(null);
        return;
      }
      try {
        setGit(await apiFetch(`/git/status?project_name=${encodeURIComponent(project)}`));
      } catch {
        setGit(null);
      }
    },
    [ws.projectId, authState],
  );

  // Start-up: find out whether accounts are on, then restore the session.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const mode = await refreshHealth();
      if (cancelled) return;
      if (mode !== "accounts") {
        setAuthState("ready");
        return;
      }
      try {
        const data = await apiFetch("/auth/me");
        if (!cancelled) {
          setUser(data.user);
          setAuthState(data.user ? "ready" : "signed-out");
        }
      } catch {
        if (!cancelled) setAuthState("signed-out");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshHealth]);

  useEffect(() => {
    if (authState !== "ready") return;
    const timer = window.setTimeout(refreshProjects, 0);
    return () => window.clearTimeout(timer);
  }, [authState, refreshProjects]);

  // A request was rejected because the session expired: back to sign-in.
  useEffect(() => {
    const onUnauthorized = () => {
      setUser(null);
      setAuthState("signed-out");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  // Refresh git info when the project name changes, debounced while typing.
  useEffect(() => {
    const timer = window.setTimeout(() => refreshGit(), 500);
    return () => window.clearTimeout(timer);
  }, [refreshGit]);

  // Hooks used by the end-to-end demo scripts.
  useEffect(() => {
    const hooks = window as unknown as Record<string, unknown>;
    hooks.__setCode = (code: string) => setFile(ws.entry, code);
    hooks.__getCode = () => ws.files[ws.entry] ?? "";
  }, [ws.entry, ws.files, setFile]);

  const signOut = useCallback(async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch {
      /* already signed out */
    }
    setUser(null);
    setToasts([]);
    setWs(EMPTY_WORKSPACE);
    setProjects([]);
    setAuthState("signed-out");
  }, []);

  const saveProject = useCallback(async () => {
    if (!ws.projectName.trim()) {
      notify("Enter a project name in the top bar first.", "error");
      return;
    }
    if (!hasCode(ws)) {
      notify("There is no code to save yet.", "error");
      return;
    }
    setProjectBusy(true);
    try {
      const data = await postJson("/save-project", {
        project_id: ws.projectId ?? "",
        project_name: ws.projectName,
        ...payload(ws),
        requirements: ws.requirements,
        traceability: ws.traceability,
        analysis: ws.analysis,
        documentation: ws.documentation,
        srs_filename: ws.srsFilename,
        metadata: { last_saved: new Date().toISOString(), testResults: ws.testResults, report: ws.report },
        base_revision: ws.revision,
      });
      update({ projectId: data.project_id, projectName: data.project_name, revision: data.revision });
      notify(`Project “${data.project_name}” saved.`, "success");
      await refreshProjects();
      await refreshGit(data.project_id);
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setProjectBusy(false);
    }
  }, [ws, notify, update, refreshProjects, refreshGit]);

  const openProject = useCallback(
    async (id: string) => {
      setProjectBusy(true);
      try {
        const data = await apiFetch(`/projects/${projectPath(id)}`);
        const language = (data.language || "python") as Language;
        const files = data.files ?? {};
        const entry = pickEntry(files, language, data.entry);
        setWs({
          ...EMPTY_WORKSPACE,
          projectId: data.project_id ?? id,
          projectName: data.project_name,
          language,
          files,
          entry,
          activeFile: entry,
          requirements: data.requirements || "",
          traceability: data.traceability || "",
          analysis: data.analysis || "",
          documentation: data.documentation || "",
          srsFilename: data.srs_filename || "",
          testResults: data.metadata?.testResults || null,
          report: data.metadata?.report || null,
          revision: data.revision ?? null,
          role: data.role || "owner",
          owner: data.owner ?? null,
        });
        const skipped: string[] = data.skipped_files || [];
        notify(
          `Opened “${data.project_name}”` +
            (data.can_edit === false ? " (view only)." : ".") +
            (skipped.length ? ` ${skipped.length} binary/large file(s) not shown.` : ""),
          "success",
        );
        setView("code");
        await refreshGit(data.project_id ?? id);
      } catch (error) {
        notify(errorText(error), "error");
      } finally {
        setProjectBusy(false);
      }
    },
    [notify, refreshGit],
  );

  const deleteProject = useCallback(
    async (id: string) => {
      const name = id.split("/").pop() ?? id;
      if (!confirmAction(`Delete project “${name}”? This cannot be undone.`)) return;
      setProjectBusy(true);
      try {
        await apiFetch(`/projects/${projectPath(id)}`, { method: "DELETE" });
        setProjects((prev) => prev.filter((p) => p.id !== id));
        if (ws.projectId === id) setWs(EMPTY_WORKSPACE);
        notify(`Project “${name}” deleted.`, "success");
      } catch (error) {
        notify(errorText(error), "error");
      } finally {
        setProjectBusy(false);
      }
    },
    [ws.projectId, notify],
  );

  const newProject = useCallback(() => {
    if (hasCode(ws) && !confirmAction("Start a new project? Unsaved changes will be lost.")) return;
    setWs(EMPTY_WORKSPACE);
    setView("code");
  }, [ws]);

  const runFullAnalysis = useCallback(async () => {
    if (!hasCode(ws)) return;
    setFullAnalysisRunning(true);
    try {
      const data = await postJson("/run-full-analysis", { ...payload(ws), requirements: ws.requirements });
      setWs((prev) => ({
        ...prev,
        report: { ...data.report, generated_at: new Date().toISOString() },
        testResults: data.test_results ?? prev.testResults,
        analysis: data.analysis || prev.analysis,
        traceability: data.traceability || prev.traceability,
        documentation: data.documentation || prev.documentation,
        ...(data.code_output
          ? {
              output: [data.code_output.output, data.code_output.error].filter(Boolean).join("\n\n"),
              outputMeta: {
                returncode: data.code_output.returncode,
                time: data.code_output.execution_time ?? 0,
                sandbox: data.code_output.sandbox,
              },
            }
          : {}),
      }));
      setView("report");
      notify("Full analysis complete.", "success");
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setFullAnalysisRunning(false);
    }
  }, [ws, notify]);

  const detectedError = useMemo(() => {
    const results = ws.testResults;
    if (results && (results.failed > 0 || results.errors > 0 || results.security_blocked)) {
      return [results.output, results.error].filter(Boolean).join("\n\n");
    }
    if (ws.outputMeta && ws.outputMeta.returncode !== 0) return ws.output;
    return "";
  }, [ws.testResults, ws.output, ws.outputMeta]);

  const proposeChange = useCallback(
    (change: PendingChange) => {
      if (changedFileCount(change, ws.files) === 0) {
        notify("The AI proposed no changes.", "info");
        return;
      }
      setPending(change);
    },
    [ws.files, notify],
  );

  function acceptChange() {
    if (!pending) return;
    const files = applyChange(ws.files, pending.files, pending.deleted);
    const entry = pickEntry(files, ws.language, ws.entry);
    const firstChanged = Object.keys(pending.files).sort()[0];
    // Old results no longer describe the new code.
    update({ files, entry, activeFile: firstChanged ?? entry, testResults: null, output: "", outputMeta: null });
    setPending(null);
    notify("Changes applied. Re-run tests to verify.", "success");
  }

  const canEdit = ws.role !== "viewer";

  const api: WorkbenchApi = {
    ws,
    update,
    setFile,
    resetWorkspace: () => setWs(EMPTY_WORKSPACE),
    view,
    goTo: setView,
    notify,
    proposeChange,
    health,
    refreshHealth: async () => {
      await refreshHealth();
    },
    openSettings: () => setShowSettings(true),
    user,
    signOut,
    projects,
    projectBusy,
    refreshProjects,
    saveProject,
    openProject,
    deleteProject,
    newProject,
    openShare: setShareTarget,
    canEdit,
    git,
    refreshGit,
    fullAnalysisRunning,
    runFullAnalysis,
    detectedError,
  };

  if (authState === "checking") {
    return <div className="boot-screen">Connecting to the workbench…</div>;
  }

  if (authState === "signed-out") {
    return (
      <LoginScreen
        onSignedIn={(signedIn) => {
          setUser(signedIn);
          setWs(EMPTY_WORKSPACE);
          setAuthState("ready");
        }}
      />
    );
  }

  const ActiveView = VIEWS[view];

  return (
    <WorkbenchContext.Provider value={api}>
      <div className="app">
        <Sidebar />
        <div className="main-column">
          <TopBar />
          <div className="workspace">
            <main className="content">
              <ActiveView />
            </main>
            <StatusPanel />
          </div>
        </div>
      </div>

      {pending && (
        <DiffReview change={pending} current={ws.files} onAccept={acceptChange} onReject={() => setPending(null)} />
      )}
      {showSettings && <SettingsModal onClose={() => setShowSettings(false)} />}
      {shareTarget && <ShareDialog project={shareTarget} onClose={() => setShareTarget(null)} />}
      <Toasts toasts={toasts} onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))} />
    </WorkbenchContext.Provider>
  );
}
