import { Bug, FilePlus2, FlaskConical, Play, Sparkles, Wrench } from "lucide-react";
import { useState } from "react";
import { CodeEditor } from "../components/CodeEditor";
import { Button, Card, EmptyState, PageHeader, Pill, Stat } from "../components/ui";
import { errorText, postJson } from "../lib/api";
import { formatPercent } from "../lib/metrics";
import { LANGUAGES, applyChange, hasCode, payload, sourceFiles, testFiles } from "../lib/project";
import { useWorkbench } from "../lib/workbench";

export function TestsView() {
  const { ws, update, setFile, notify, proposeChange, goTo, health, canEdit } = useWorkbench();
  const [instruction, setInstruction] = useState("");
  const [generating, setGenerating] = useState(false);
  const [running, setRunning] = useState(false);
  const [fixing, setFixing] = useState(false);
  const [selected, setSelected] = useState("");

  const spec = LANGUAGES[ws.language];
  const tests = testFiles(ws);
  const current = tests.includes(selected) ? selected : tests[0] ?? "";
  const canTest = health.languages[ws.language]?.test ?? true;

  async function generate() {
    setGenerating(true);
    try {
      const data = await postJson("/generate-tests", { ...payload(ws), instruction, requirements: ws.requirements });
      if (!tests.length) {
        update({ files: applyChange(ws.files, data.files), testResults: null });
        setSelected(Object.keys(data.files).sort()[0] ?? "");
        notify("Tests generated.", "success");
      } else {
        proposeChange({ title: "Regenerated tests", files: data.files });
      }
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setGenerating(false);
    }
  }

  async function run() {
    setRunning(true);
    update({ testResults: null });
    try {
      update({ testResults: await postJson("/run-tests", payload(ws)) });
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setRunning(false);
    }
  }

  async function fixWithAi() {
    const results = ws.testResults;
    if (!results) return;
    setFixing(true);
    try {
      const data = await postJson("/fix-code", {
        ...payload(ws),
        error: [results.output, results.error].filter(Boolean).join("\n").slice(-6000),
      });
      proposeChange({ title: "AI fix for the failing tests", files: data.files, deleted: data.deleted });
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setFixing(false);
    }
  }

  function addTestFile() {
    let path = spec.test;
    for (let i = 2; path in ws.files; i++) path = spec.test.replace(/(\.[a-z]+)$/i, `${i}$1`);
    update({ files: { ...ws.files, [path]: "" } });
    setSelected(path);
  }

  const results = ws.testResults;
  const total = results ? results.passed + results.failed + results.errors : 0;
  const failing = !!results && (results.failed > 0 || results.errors > 0);

  return (
    <div className="view">
      <PageHeader
        icon={FlaskConical}
        title="Test Suite"
        subtitle={`${spec.framework} tests for your ${spec.label} project — run with coverage, repaired by AI.`}
        actions={!canTest && <Pill tone="danger">{spec.framework} is not installed on the server</Pill>}
      />

      {!hasCode(ws) || sourceFiles(ws).length === 0 ? (
        <Card>
          <EmptyState
            icon={FlaskConical}
            title="No code to test yet"
            text="Write or generate code in Code Studio first, or let Auto Build create both."
            action={<Button onClick={() => goTo("code")}>Go to Code Studio</Button>}
          />
        </Card>
      ) : (
        <>
          <div className="prompt-bar">
            <Sparkles size={18} className="prompt-icon" />
            <input
              id="test-instruction"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Optional focus, e.g. “cover negative numbers and empty input”"
            />
            <div className="prompt-actions">
              <Button
                id="generate-tests-btn"
                variant="primary"
                icon={Sparkles}
                onClick={generate}
                loading={generating}
                disabled={!canEdit}
              >
                {tests.length ? "Regenerate" : "Generate tests"}
              </Button>
            </div>
          </div>

          {tests.length > 0 && (
            <div className="file-tabs">
              {tests.map((path) => (
                <button key={path} className={current === path ? "active" : ""} onClick={() => setSelected(path)}>
                  <FlaskConical size={13} /> {path}
                </button>
              ))}
              {canEdit && (
                <button onClick={addTestFile} title="New test file">
                  <FilePlus2 size={13} />
                </button>
              )}
            </div>
          )}

          <CodeEditor
            filename={current || spec.test}
            badge={spec.framework}
            height={380}
            readOnly={!canEdit}
            value={current ? ws.files[current] : ""}
            onChange={(content) => setFile(current || spec.test, content)}
            actions={
              <Button
                id="run-tests-btn"
                size="sm"
                variant="success"
                icon={Play}
                onClick={run}
                loading={running}
                disabled={!tests.length}
              >
                Run all tests
              </Button>
            }
          />

          {results && (
            <Card
              title="Results"
              icon={failing ? Bug : FlaskConical}
              className={failing ? "card-warning" : "card-success"}
              actions={
                <>
                  {results.sandbox && (
                    <Pill tone="info">{results.sandbox === "container" ? "sandbox container" : "local sandbox"}</Pill>
                  )}
                  {failing && (
                    <>
                      <Button size="sm" icon={Bug} onClick={() => goTo("debugger")}>
                        Explain
                      </Button>
                      <Button size="sm" variant="primary" icon={Wrench} onClick={fixWithAi} loading={fixing} disabled={!canEdit}>
                        Fix with AI
                      </Button>
                    </>
                  )}
                </>
              }
            >
              <div className="stat-grid">
                <Stat label="Passed" value={results.passed} tone="success" />
                <Stat label="Failed" value={results.failed} tone={results.failed ? "danger" : "neutral"} />
                <Stat label="Errors" value={results.errors} tone={results.errors ? "danger" : "neutral"} />
                <Stat
                  label="Pass rate"
                  value={formatPercent(total ? Math.round((results.passed / total) * 100) : null)}
                  progress={total ? (results.passed / total) * 100 : null}
                />
                <Stat label="Line coverage" value={formatPercent(results.coverage_percent)} progress={results.coverage_percent} />
                <Stat label="Time" value={`${results.execution_time}s`} />
              </div>
              {results.security_blocked && <Pill tone="danger">Blocked by sandbox</Pill>}
              {(results.output || results.error) && (
                <details className="details" open={failing}>
                  <summary>Test output</summary>
                  <pre className="console">{[results.output, results.error].filter(Boolean).join("\n\n")}</pre>
                </details>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
