import { Eye, Folder, Gauge, LogOut, Save, Settings, Share2 } from "lucide-react";
import { hasCode } from "../lib/project";
import { useWorkbench } from "../lib/workbench";
import { Button, IconButton, Pill } from "./ui";

const HEALTH_LABEL = {
  checking: "Checking…",
  ready: "Local AI ready",
  degraded: "AI degraded",
  unreachable: "Backend offline",
};

export function TopBar() {
  const {
    ws,
    update,
    saveProject,
    projectBusy,
    health,
    openSettings,
    runFullAnalysis,
    fullAnalysisRunning,
    user,
    signOut,
    canEdit,
    projects,
    openShare,
  } = useWorkbench();
  const saved = !!ws.projectId && projects.some((p) => p.id === ws.projectId);

  return (
    <header className="topbar">
      <div className="project-field">
        <Folder size={16} />
        <input
          id="project-name-input"
          type="text"
          placeholder="Untitled project"
          value={ws.projectName}
          // Renaming saves a new project (a copy in your own space); the original stays as it is.
          onChange={(e) =>
            update({ projectName: e.target.value, projectId: null, revision: null, role: "owner", owner: null })
          }
          onKeyDown={(e) => e.key === "Enter" && saveProject()}
          aria-label="Project name"
          readOnly={!canEdit}
        />
        {ws.owner && user && ws.owner !== user.username && <Pill tone="info">by {ws.owner}</Pill>}
        {canEdit ? (
          <Button id="save-project-btn" size="sm" icon={Save} onClick={saveProject} loading={projectBusy}>
            Save
          </Button>
        ) : (
          <Pill tone="warning" icon={Eye}>
            View only
          </Pill>
        )}
      </div>

      <div className="topbar-right">
        <button className={`health-pill health-${health.state}`} onClick={openSettings} title={health.detail || "Open settings"}>
          <span className="health-dot" />
          {HEALTH_LABEL[health.state]}
        </button>
        {user && saved && ws.role === "owner" && (
          <Button variant="ghost" icon={Share2} onClick={() => ws.projectId && openShare(ws.projectId)} id="share-project-btn">
            Share
          </Button>
        )}
        <Button
          variant="primary"
          icon={Gauge}
          onClick={runFullAnalysis}
          loading={fullAnalysisRunning}
          disabled={!hasCode(ws)}
          className="full-analysis-btn-top"
          title="Review security, quality, tests and requirement coverage in one go"
        >
          {fullAnalysisRunning ? "Analyzing…" : "Full Analysis"}
        </Button>
        <IconButton icon={Settings} label="Settings" onClick={openSettings} />
        {user && (
          <div className="user-chip" title={user.is_admin ? "Administrator" : "Signed in"}>
            <div className="avatar">{user.username[0]?.toUpperCase()}</div>
            <span className="user-name">{user.username}</span>
            <IconButton icon={LogOut} label="Sign out" onClick={signOut} id="sign-out-btn" />
          </div>
        )}
      </div>
    </header>
  );
}
