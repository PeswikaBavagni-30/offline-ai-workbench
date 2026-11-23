import {
  ArrowRight,
  CheckCircle2,
  Circle,
  Code2,
  FileSearch,
  FlaskConical,
  Loader2,
  MinusCircle,
  Play,
  Sparkles,
  Square,
  Table2,
  Wrench,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { useRef, useState } from "react";
import { Button, Card, Notice, PageHeader, Pill, Stat } from "../components/ui";
import { errorText, isAbort, streamEvents, type ApiData } from "../lib/api";
import { countRequirements, formatPercent, parseTraceability } from "../lib/metrics";
import { LANGUAGES, LANGUAGE_IDS, hasCode, pickEntry } from "../lib/project";
import { useExtraction } from "../lib/useExtraction";
import { useWorkbench } from "../lib/workbench";
import type { Language } from "../types";

type StepId = "code" | "tests" | "run" | "fix" | "traceability";
type StepStatus = "pending" | "running" | "done" | "failed" | "skipped" | "error";
type StepState = { status: StepStatus; detail: string; attempt?: number };

const STEPS: { id: StepId; title: string; icon: LucideIcon; idle: string }[] = [
  { id: "code", title: "Write code", icon: Code2, idle: "AI implements every requirement, split into modules" },
  { id: "tests", title: "Write tests", icon: FlaskConical, idle: "One test per requirement (pytest, node:test or JUnit)" },
  { id: "run", title: "Run tests", icon: Play, idle: "Executed in the local sandbox" },
  { id: "fix", title: "Self-repair", icon: Wrench, idle: "If tests fail, AI fixes and re-runs" },
  { id: "traceability", title: "Traceability", icon: Table2, idle: "Maps requirements → code → tests" },
];

const INITIAL: Record<StepId, StepState> = {
  code: { status: "pending", detail: "" },
  tests: { status: "pending", detail: "" },
  run: { status: "pending", detail: "" },
  fix: { status: "pending", detail: "" },
  traceability: { status: "pending", detail: "" },
};

function StatusIcon({ status }: { status: StepStatus }) {
  switch (status) {
    case "running":
      return <Loader2 size={18} className="spin" />;
    case "done":
      return <CheckCircle2 size={18} />;
    case "failed":
    case "error":
      return <XCircle size={18} />;
    case "skipped":
      return <MinusCircle size={18} />;
    default:
      return <Circle size={18} />;
  }
}

export function AutoBuildView() {
  const { ws, update, notify, goTo, health } = useWorkbench();
  const [steps, setSteps] = useState<Record<StepId, StepState>>(INITIAL);
  const [running, setRunning] = useState(false);
  const extraction = useExtraction();
  const [instruction, setInstruction] = useState("");
  const [attempts, setAttempts] = useState(2);
  const [outcome, setOutcome] = useState<ApiData | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reqCount = countRequirements(ws.requirements);

  async function build() {
    if (hasCode(ws) && !window.confirm("Auto Build replaces all files of the current project. Continue?")) return;

    const controller = new AbortController();
    abortRef.current = controller;
    setRunning(true);
    setOutcome(null);
    setSteps(INITIAL);
    update({ testResults: null, traceability: "", report: null });

    try {
      await streamEvents(
        "/auto-build",
        { requirements: ws.requirements, instruction, max_fix_attempts: attempts, language: ws.language },
        (event) => {
          if (event.type === "step") {
            const id = event.step as StepId;
            setSteps((prev) => ({ ...prev, [id]: { status: event.status, detail: event.detail, attempt: event.attempt } }));
            if (event.files) {
              const entry = pickEntry(event.files, ws.language, LANGUAGES[ws.language].entry);
              update({ files: event.files, entry, activeFile: entry });
            }
            if (event.test_results) update({ testResults: event.test_results });
            if (event.traceability !== undefined) update({ traceability: event.traceability });
          } else if (event.type === "result") {
            setOutcome(event);
            setSteps((prev) =>
              prev.fix.status === "pending" ? { ...prev, fix: { status: "skipped", detail: "Not needed" } } : prev,
            );
            notify(
              event.success ? "Build complete — all tests pass." : "Build finished, but some tests still fail.",
              event.success ? "success" : "info",
            );
          } else if (event.type === "error") {
            setOutcome(event);
            notify(event.detail, "error");
          }
        },
        controller.signal,
      );
    } catch (error) {
      if (!isAbort(error)) notify(errorText(error), "error");
      else notify("Build stopped.", "info");
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  }

  const results = ws.testResults;
  const trace = parseTraceability(ws.traceability);

  return (
    <div className="view">
      <PageHeader
        icon={Sparkles}
        title="Auto Build"
        subtitle="From requirements to tested, traceable code — written, tested and repaired by your local AI."
      />

      <div className="hero">
        <div className="hero-flow" aria-hidden>
          <span>Requirements</span>
          <ArrowRight size={14} />
          <span>Code</span>
          <ArrowRight size={14} />
          <span>Tests</span>
          <ArrowRight size={14} />
          <span>Self-repair</span>
          <ArrowRight size={14} />
          <span>Traceability</span>
        </div>
      </div>

      <div className="grid-2">
        <Card
          title="1 · Requirements"
          subtitle={reqCount ? `${reqCount} requirements ready` : "Write them, or extract them from your SRS"}
          icon={FileSearch}
          actions={
            ws.srsFilename ? (
              extraction.extracting ? (
                <>
                  <Pill tone="accent">{extraction.label}</Pill>
                  <Button size="sm" variant="danger" icon={Square} onClick={extraction.stop}>
                    Stop
                  </Button>
                </>
              ) : (
                <Button size="sm" icon={FileSearch} onClick={() => extraction.start(false)} disabled={running}>
                  Extract from{" "}
                  {(ws.srsFilename.split("/").pop() ?? "").length > 18 ? "SRS" : ws.srsFilename.split("/").pop()}
                </Button>
              )
            ) : (
              <Button size="sm" variant="ghost" onClick={() => goTo("requirements")}>
                Upload SRS
              </Button>
            )
          }
        >
          <textarea
            className="textarea mono"
            rows={11}
            value={ws.requirements}
            onChange={(e) => update({ requirements: e.target.value })}
            placeholder={"REQ-001: The system shall add two numbers.\nREQ-002: The system shall reject division by zero with a ValueError."}
            disabled={running}
          />
        </Card>

        <Card title="2 · Build settings" subtitle="Optional guidance for the AI" icon={Wrench}>
          <div className="stack">
            <div className="field">
              <label htmlFor="build-language">Language</label>
              <select
                id="build-language"
                value={ws.language}
                onChange={(e) => update({ language: e.target.value as Language })}
                disabled={running}
              >
                {LANGUAGE_IDS.map((id) => (
                  <option key={id} value={id} disabled={health.languages[id]?.test === false}>
                    {LANGUAGES[id].label} ({LANGUAGES[id].framework})
                    {health.languages[id]?.test === false ? " — not installed on server" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="build-instruction">Extra instruction</label>
              <input
                id="build-instruction"
                value={instruction}
                onChange={(e) => setInstruction(e.target.value)}
                placeholder="e.g. Use a Calculator class with a history of results"
                disabled={running}
              />
            </div>
            <div className="field">
              <label htmlFor="fix-attempts">Self-repair attempts when tests fail</label>
              <select
                id="fix-attempts"
                value={attempts}
                onChange={(e) => setAttempts(Number(e.target.value))}
                disabled={running}
              >
                {[0, 1, 2, 3].map((n) => (
                  <option key={n} value={n}>
                    {n === 0 ? "Off" : `${n} attempt${n > 1 ? "s" : ""}`}
                  </option>
                ))}
              </select>
            </div>
            <div className="build-actions">
              {running ? (
                <Button variant="danger" icon={Square} onClick={() => abortRef.current?.abort()} size="lg">
                  Stop
                </Button>
              ) : (
                <Button
                  id="auto-build-btn"
                  variant="primary"
                  size="lg"
                  icon={Sparkles}
                  onClick={build}
                  disabled={!ws.requirements.trim()}
                >
                  Build it
                </Button>
              )}
              <span className="muted small">Takes 1–5 minutes on CPU, depending on your machine.</span>
            </div>
          </div>
        </Card>
      </div>

      <Card title="Pipeline" subtitle="Live progress from the local models" icon={Play}>
        <ol className="pipeline">
          {STEPS.map(({ id, title, icon: Icon, idle }) => {
            const state = steps[id];
            return (
              <li key={id} className={`pipeline-step step-${state.status}`}>
                <div className="pipeline-marker">
                  <StatusIcon status={state.status} />
                </div>
                <div className="pipeline-body">
                  <div className="pipeline-title">
                    <Icon size={15} />
                    <strong>{title}</strong>
                    {state.attempt && id !== "code" && id !== "tests" && <Pill>attempt {state.attempt}</Pill>}
                  </div>
                  <p>{state.detail || idle}</p>
                </div>
              </li>
            );
          })}
        </ol>
      </Card>

      {outcome && (
        <Card
          title={outcome.success ? "Build succeeded" : outcome.type === "error" ? "Build stopped" : "Build needs attention"}
          subtitle={outcome.type === "error" ? outcome.detail : "Results are now loaded in every tab"}
          icon={outcome.success ? CheckCircle2 : XCircle}
          className={outcome.success ? "card-success" : "card-warning"}
          actions={
            <>
              <Button size="sm" icon={Code2} onClick={() => goTo("code")}>
                Open code
              </Button>
              <Button size="sm" icon={FlaskConical} onClick={() => goTo("tests")}>
                Open tests
              </Button>
              <Button size="sm" icon={Table2} onClick={() => goTo("requirements")}>
                Traceability
              </Button>
            </>
          }
        >
          <div className="stat-grid">
            <Stat
              label="Tests passed"
              value={results ? `${results.passed}/${results.passed + results.failed + results.errors}` : "—"}
              tone={outcome.success ? "success" : "warning"}
            />
            <Stat label="Line coverage" value={formatPercent(results?.coverage_percent)} progress={results?.coverage_percent} />
            <Stat label="Self-repairs" value={outcome.fix_attempts ?? 0} />
            <Stat
              label="Requirements covered"
              value={trace.total ? `${trace.covered}/${trace.total}` : "—"}
              tone={trace.total && trace.covered === trace.total ? "success" : "neutral"}
            />
          </div>
          {!outcome.success && outcome.type !== "error" && (
            <Notice tone="warning">
              Some tests still fail. Open the AI Debugger to inspect the failure, or run Auto Build again with more
              self-repair attempts.
            </Notice>
          )}
        </Card>
      )}
    </div>
  );
}
