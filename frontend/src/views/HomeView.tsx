import { ArrowRight, CheckCircle2, FileText, Lock, ShieldCheck, Sparkles, Wand2 } from "lucide-react";
import { Button } from "../components/ui";
import { countRequirements } from "../lib/metrics";
import { hasCode } from "../lib/project";
import { useWorkbench } from "../lib/workbench";
import type { ViewId } from "../types";

const EXAMPLE = `REQ-001: The system shall add two numbers and return the result.
REQ-002: The system shall return True if a text is a palindrome, ignoring case and spaces.
REQ-003: The system shall count the words in a sentence.`;

type Step = {
  n: number;
  title: string;
  text: string;
  done: boolean;
  action: string;
  view: ViewId;
  icon: typeof FileText;
};

export function HomeView() {
  const { ws, update, goTo, health } = useWorkbench();
  const reqCount = countRequirements(ws.requirements);
  const results = ws.testResults;

  const steps: Step[] = [
    {
      n: 1,
      title: "Describe what you want",
      text: "Upload a requirements document (PDF, Markdown or text) or simply type your requirements.",
      done: reqCount > 0,
      action: reqCount ? `${reqCount} requirements added` : "Add requirements",
      view: "requirements",
      icon: FileText,
    },
    {
      n: 2,
      title: "Let the AI build it",
      text: "Auto Build writes the code and tests, runs them safely, and fixes failures on its own.",
      done: hasCode(ws),
      action: hasCode(ws) ? "Open the code" : "Start Auto Build",
      view: hasCode(ws) ? "code" : "build",
      icon: Wand2,
    },
    {
      n: 3,
      title: "Check and share the result",
      text: "See which tests pass, review security and quality, then export a project report.",
      done: !!results && results.failed + results.errors === 0 && results.passed > 0,
      action: "Review quality",
      view: "quality",
      icon: ShieldCheck,
    },
  ];
  const next = steps.find((s) => !s.done) ?? steps[2];

  function tryExample() {
    update({ requirements: EXAMPLE });
    goTo("build");
  }

  return (
    <div className="view home">
      <section className="home-hero">
        <span className="home-kicker">
          <Lock size={13} /> Runs 100% on your computer · no cloud, no data leaves your machine
        </span>
        <h1>Turn requirements into tested code with your own local AI.</h1>
        <p>
          Write down what the software should do. The workbench writes the code, writes tests for it, runs them in
          a safe sandbox and fixes what fails.
        </p>
        <div className="home-actions">
          <Button variant="primary" size="lg" icon={ArrowRight} onClick={() => goTo(next.view)}>
            {steps.every((s) => s.done) ? "Review your project" : `Step ${next.n}: ${next.title}`}
          </Button>
          <Button size="lg" icon={Sparkles} onClick={tryExample}>
            Try an example
          </Button>
        </div>
        {health.state !== "ready" && health.state !== "checking" && (
          <p className="home-warning">
            ⚠ The local AI isn't fully ready ({health.detail || health.state}). Open Settings in the top bar to see
            what's missing.
          </p>
        )}
      </section>

      <h2 className="home-section-title">How it works</h2>
      <div className="home-steps">
        {steps.map((s) => (
          <button key={s.n} className={`home-step ${s.done ? "done" : ""} ${s === next ? "next" : ""}`} onClick={() => goTo(s.view)}>
            <div className="home-step-num">{s.done ? <CheckCircle2 size={18} /> : s.n}</div>
            <s.icon size={20} className="home-step-icon" />
            <h3>{s.title}</h3>
            <p>{s.text}</p>
            <span className="home-step-action">
              {s.action} <ArrowRight size={13} />
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}
