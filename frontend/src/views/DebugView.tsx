import { Bug, CheckCircle2, MessageSquareText, Wrench } from "lucide-react";
import { useState } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Card, EmptyState, PageHeader } from "../components/ui";
import { errorText, postJson, streamText } from "../lib/api";
import { hasCode, payload } from "../lib/project";
import { useWorkbench } from "../lib/workbench";

export function DebugView() {
  const { ws, detectedError, notify, proposeChange, goTo, canEdit } = useWorkbench();
  const [explanation, setExplanation] = useState("");
  const [explaining, setExplaining] = useState(false);
  const [fixing, setFixing] = useState(false);

  async function explain() {
    setExplaining(true);
    setExplanation("");
    try {
      await streamText("/stream/debug-code", { ...payload(ws), error: detectedError.slice(-6000) }, setExplanation);
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setExplaining(false);
    }
  }

  async function fix() {
    setFixing(true);
    try {
      const data = await postJson("/fix-code", { ...payload(ws), error: detectedError.slice(-6000) });
      proposeChange({ title: "AI fix for the captured error", files: data.files, deleted: data.deleted });
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setFixing(false);
    }
  }

  return (
    <div className="view">
      <PageHeader
        icon={Bug}
        title="AI Debugger"
        subtitle="Errors from running code or tests are captured here automatically."
      />

      {!detectedError ? (
        <Card>
          <EmptyState
            icon={CheckCircle2}
            title="No errors captured"
            text="Run your code or tests. If anything fails, the trace shows up here, ready to explain or fix."
            action={<Button onClick={() => goTo("code")}>Run code</Button>}
          />
        </Card>
      ) : (
        <>
          <Card
            title="Captured error"
            icon={Bug}
            className="card-danger"
            actions={
              <>
                <Button size="sm" icon={MessageSquareText} onClick={explain} loading={explaining}>
                  Explain
                </Button>
                <Button size="sm" variant="primary" icon={Wrench} onClick={fix} loading={fixing} disabled={!hasCode(ws) || !canEdit}>
                  Fix automatically
                </Button>
              </>
            }
            flush
          >
            <pre className="console console-error">{detectedError}</pre>
          </Card>

          {(explanation || explaining) && (
            <Card title="Diagnosis" icon={MessageSquareText}>
              {explanation ? <Markdown streaming={explaining}>{explanation}</Markdown> : <p className="muted">Thinking…</p>}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
