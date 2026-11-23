import {
  CheckCircle2,
  Circle,
  CircleAlert,
  Code2,
  FileText,
  FlaskConical,
  GitBranch,
  ListChecks,
  ShieldCheck,
  BookOpen,
  Table2,
  type LucideIcon,
} from "lucide-react";
import { countRequirements, formatPercent, parseTraceability } from "../lib/metrics";
import { LANGUAGES, sourceFiles, testFiles, totalLines } from "../lib/project";
import { useWorkbench } from "../lib/workbench";
import type { ViewId } from "../types";

type Item = { label: string; detail: string; state: "done" | "warn" | "todo"; icon: LucideIcon; view: ViewId };

export function StatusPanel() {
  const { ws, git, goTo } = useWorkbench();
  const results = ws.testResults;
  const reqCount = countRequirements(ws.requirements);
  const trace = parseTraceability(ws.traceability);
  const testsFailing = !!results && (results.failed > 0 || results.errors > 0);
  const sources = sourceFiles(ws);
  const tests = testFiles(ws);

  const items: Item[] = [
    {
      label: "SRS document",
      detail: ws.srsFilename.split("/").pop() || "Not uploaded",
      state: ws.srsFilename ? "done" : "todo",
      icon: FileText,
      view: "requirements",
    },
    {
      label: "Requirements",
      detail: reqCount ? `${reqCount} defined` : "None yet",
      state: reqCount ? "done" : "todo",
      icon: ListChecks,
      view: "requirements",
    },
    {
      label: `${LANGUAGES[ws.language].label} code`,
      detail: sources.length
        ? `${sources.length} file${sources.length === 1 ? "" : "s"} · ${totalLines(ws.files, sources)} lines`
        : "Empty",
      state: sources.length ? "done" : "todo",
      icon: Code2,
      view: "code",
    },
    {
      label: "Tests",
      detail: results
        ? `${results.passed} passed · ${results.failed + results.errors} failing`
        : tests.length
          ? `${tests.length} file${tests.length === 1 ? "" : "s"}, not run`
          : "Not written",
      state: results ? (testsFailing ? "warn" : "done") : "todo",
      icon: FlaskConical,
      view: "tests",
    },
    {
      label: "Traceability",
      detail: trace.total ? `${trace.covered}/${trace.total} covered` : "Not mapped",
      state: trace.total ? (trace.covered === trace.total ? "done" : "warn") : "todo",
      icon: Table2,
      view: "requirements",
    },
    {
      label: "Security audit",
      detail: ws.analysis ? "Reviewed" : "Pending",
      state: ws.analysis ? "done" : "todo",
      icon: ShieldCheck,
      view: "quality",
    },
    {
      label: "Documentation",
      detail: ws.documentation ? "Generated" : "Pending",
      state: ws.documentation ? "done" : "todo",
      icon: BookOpen,
      view: "quality",
    },
    {
      label: "Git",
      detail: git?.is_repo
        ? `${git.commits_count} commit${git.commits_count === 1 ? "" : "s"} on ${git.branch}`
        : "Not initialized",
      state: git?.is_repo ? "done" : "todo",
      icon: GitBranch,
      view: "git",
    },
  ];

  const score = Math.round(
    (items.reduce((sum, item) => sum + (item.state === "done" ? 1 : item.state === "warn" ? 0.5 : 0), 0) /
      items.length) *
      100,
  );
  const circumference = 2 * Math.PI * 34;

  return (
    <aside className="status-panel">
      <div className="score-card">
        <svg viewBox="0 0 80 80" className="score-ring" aria-hidden>
          <defs>
            <linearGradient id="ring-gradient" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="var(--accent-1)" />
              <stop offset="100%" stopColor="var(--accent-2)" />
            </linearGradient>
          </defs>
          <circle cx="40" cy="40" r="34" className="ring-track" />
          <circle
            cx="40"
            cy="40"
            r="34"
            className="ring-value"
            strokeDasharray={circumference}
            strokeDashoffset={circumference * (1 - score / 100)}
          />
        </svg>
        <div className="score-text">
          <strong>{score}%</strong>
          <span>project readiness</span>
        </div>
      </div>

      {results && (
        <div className="mini-stats">
          <div>
            <span>Pass rate</span>
            <strong>
              {formatPercent(
                results.passed + results.failed + results.errors
                  ? Math.round((results.passed / (results.passed + results.failed + results.errors)) * 100)
                  : null,
              )}
            </strong>
          </div>
          <div>
            <span>Coverage</span>
            <strong>{formatPercent(results.coverage_percent)}</strong>
          </div>
        </div>
      )}

      <div className="checklist">
        {items.map(({ label, detail, state, icon: Icon, view }) => (
          <button key={label} className={`check-item check-${state}`} onClick={() => goTo(view)}>
            <Icon size={15} className="check-icon" />
            <div className="check-text">
              <span>{label}</span>
              <small>{detail}</small>
            </div>
            {state === "done" ? (
              <CheckCircle2 size={16} className="check-state" />
            ) : state === "warn" ? (
              <CircleAlert size={16} className="check-state" />
            ) : (
              <Circle size={16} className="check-state" />
            )}
          </button>
        ))}
      </div>

      <p className="security-footnote">
        Everything runs on this machine with local Ollama models. Code runs in a restricted sandbox (static checks +
        resource limits), not a full VM.
      </p>
    </aside>
  );
}
