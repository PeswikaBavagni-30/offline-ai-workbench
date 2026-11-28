import {
  Bug,
  Code2,
  FileBarChart,
  FileText,
  FlaskConical,
  FolderOpen,
  GitBranch,
  Home,
  Plus,
  Share2,
  ShieldCheck,
  Sparkles,
  Trash2,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { countRequirements } from "../lib/metrics";
import { useWorkbench } from "../lib/workbench";
import type { ViewId } from "../types";
import { IconButton } from "./ui";

type NavItem = { id: ViewId; label: string; hint: string; icon: LucideIcon; navId: string };

// Ordered like the real workflow so new users can follow it top to bottom.
const GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "",
    items: [{ id: "home", label: "Getting started", hint: "What this app does", icon: Home, navId: "nav-tab-home" }],
  },
  {
    title: "1 · Describe",
    items: [
      { id: "requirements", label: "Requirements", hint: "Upload or write what to build", icon: FileText, navId: "nav-tab-srs" },
    ],
  },
  {
    title: "2 · Build",
    items: [
      { id: "build", label: "Auto Build", hint: "AI writes, tests and fixes", icon: Sparkles, navId: "nav-tab-build" },
      { id: "code", label: "Code Studio", hint: "Edit files, ask AI for changes", icon: Code2, navId: "nav-tab-code" },
      { id: "tests", label: "Tests", hint: "Run and generate tests", icon: FlaskConical, navId: "nav-tab-tests" },
      { id: "debugger", label: "AI Debugger", hint: "Explain and fix errors", icon: Bug, navId: "nav-tab-debugger" },
    ],
  },
  {
    title: "3 · Review",
    items: [
      { id: "quality", label: "Quality & Docs", hint: "Security review, documentation", icon: ShieldCheck, navId: "nav-tab-analysis" },
      { id: "report", label: "Project Report", hint: "Scores and export", icon: FileBarChart, navId: "nav-tab-report" },
      { id: "git", label: "Version Control", hint: "Save snapshots with Git", icon: GitBranch, navId: "nav-tab-git" },
    ],
  },
];

export function Sidebar() {
  const {
    view,
    goTo,
    ws,
    detectedError,
    git,
    projects,
    openProject,
    deleteProject,
    newProject,
    projectBusy,
    user,
    openShare,
  } = useWorkbench();

  function badgeFor(id: ViewId) {
    const results = ws.testResults;
    switch (id) {
      case "build":
        return <span className="nav-badge badge-accent">AI</span>;
      case "code": {
        const count = Object.keys(ws.files).length;
        return count ? <span className="nav-badge">{count}</span> : null;
      }
      case "tests":
        if (!results) return null;
        return results.failed || results.errors ? (
          <span className="nav-badge badge-danger">{results.failed + results.errors} ✗</span>
        ) : (
          <span className="nav-badge badge-success">{results.passed} ✓</span>
        );
      case "debugger":
        return detectedError ? <span className="nav-badge badge-danger">!</span> : null;
      case "requirements": {
        const count = countRequirements(ws.requirements);
        return count ? <span className="nav-badge">{count}</span> : null;
      }
      case "git": {
        const changes = git?.is_repo ? git.modified.length + git.untracked.length : 0;
        return changes ? <span className="nav-badge badge-warning">{changes}</span> : null;
      }
      default:
        return null;
    }
  }

  return (
    <aside className="sidebar">
      <button className="brand" onClick={() => goTo("home")} title="Getting started">
        <div className="brand-logo">
          <Zap size={18} />
        </div>
        <div>
          <div className="brand-title">Offline AI Workbench</div>
          <div className="brand-subtitle">Your private AI coding assistant</div>
        </div>
      </button>

      <nav className="nav" aria-label="Workbench sections">
        {GROUPS.map((group) => (
          <div className="nav-group" key={group.title}>
            {group.title && <div className="nav-group-title">{group.title}</div>}
            {group.items.map(({ id, label, hint, icon: Icon, navId }) => (
              <button
                key={id}
                id={navId}
                className={`nav-item ${view === id ? "active" : ""}`}
                onClick={() => goTo(id)}
                title={hint}
              >
                <Icon size={17} />
                <span className="nav-text">
                  <span className="nav-label">{label}</span>
                  <span className="nav-hint">{hint}</span>
                </span>
                {badgeFor(id)}
              </button>
            ))}
          </div>
        ))}
      </nav>

      <div className="projects">
        <div className="projects-header">
          <span className="nav-group-title">Projects</span>
          <IconButton icon={Plus} label="New project" onClick={newProject} />
        </div>
        <div className="project-list">
          {projects.length === 0 && (
            <p id="no-projects-msg" className="muted small project-empty">
              No saved projects yet.
            </p>
          )}
          {projects.map((project) => (
            <div
              key={project.id}
              data-project={project.id}
              className={`project-row ${ws.projectId === project.id ? "active" : ""}`}
            >
              <button
                id={`load-project-${project.id}`}
                className="project-open"
                onClick={() => openProject(project.id)}
                disabled={projectBusy}
                title={project.shared ? `${project.name} — shared by ${project.owner} (${project.role})` : `Open ${project.name}`}
              >
                <FolderOpen size={14} />
                <span>{project.name}</span>
                {project.shared && <span className="project-shared">{project.owner}</span>}
              </button>
              {user && project.role === "owner" && (
                <IconButton
                  icon={Share2}
                  label={`Share ${project.name}`}
                  className="project-delete"
                  onClick={() => openShare(project.id)}
                />
              )}
              {project.role === "owner" && (
                <IconButton
                  id={`delete-project-${project.id}`}
                  icon={Trash2}
                  label={`Delete ${project.name}`}
                  className="project-delete"
                  onClick={() => deleteProject(project.id)}
                  disabled={projectBusy}
                />
              )}
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
