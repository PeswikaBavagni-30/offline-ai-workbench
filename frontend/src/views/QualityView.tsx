import { BookOpen, Copy, Download, ShieldCheck, Sparkles } from "lucide-react";
import { useState } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Card, EmptyState, PageHeader, Pill } from "../components/ui";
import { errorText, streamText } from "../lib/api";
import { downloadText, slug } from "../lib/download";
import { extractAnalysisMetrics } from "../lib/metrics";
import { hasCode, payload } from "../lib/project";
import { useWorkbench } from "../lib/workbench";

type Tab = "audit" | "docs";

export function QualityView() {
  const { ws, update, notify, goTo } = useWorkbench();
  const [tab, setTab] = useState<Tab>("audit");
  const [auditing, setAuditing] = useState(false);
  const [documenting, setDocumenting] = useState(false);

  async function audit() {
    setAuditing(true);
    update({ analysis: "" });
    try {
      await streamText("/stream/analyze-code", payload(ws), (text) => update({ analysis: text }));
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setAuditing(false);
    }
  }

  async function document() {
    setDocumenting(true);
    update({ documentation: "" });
    try {
      await streamText("/stream/generate-documentation", payload(ws), (text) => update({ documentation: text }));
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setDocumenting(false);
    }
  }

  async function copyDocs() {
    try {
      await navigator.clipboard.writeText(ws.documentation);
      notify("Documentation copied.", "success");
    } catch {
      notify("Clipboard is not available here.", "error");
    }
  }

  const metrics = extractAnalysisMetrics(ws.analysis);

  return (
    <div className="view">
      <PageHeader
        icon={ShieldCheck}
        title="Quality & Docs"
        subtitle="AI code review, security audit and technical documentation — streamed as they are written."
      />

      {!hasCode(ws) ? (
        <Card>
          <EmptyState
            icon={ShieldCheck}
            title="Nothing to review yet"
            text="Write or generate code first."
            action={<Button onClick={() => goTo("code")}>Go to Code Studio</Button>}
          />
        </Card>
      ) : (
        <>
          <div className="segmented">
            <button className={tab === "audit" ? "active" : ""} onClick={() => setTab("audit")}>
              <ShieldCheck size={15} /> Security & quality
            </button>
            <button className={tab === "docs" ? "active" : ""} onClick={() => setTab("docs")}>
              <BookOpen size={15} /> Documentation
            </button>
          </div>

          {tab === "audit" ? (
            <Card
              title="Code review"
              subtitle="Maintainability, security, performance and concrete improvements"
              icon={ShieldCheck}
              actions={
                <>
                  {metrics.security !== null && (
                    <Pill tone={metrics.security ? "danger" : "success"}>{metrics.security} security</Pill>
                  )}
                  {metrics.quality !== null && (
                    <Pill tone={metrics.quality ? "warning" : "success"}>{metrics.quality} quality</Pill>
                  )}
                  <Button size="sm" variant="primary" icon={Sparkles} onClick={audit} loading={auditing}>
                    {ws.analysis ? "Re-run" : "Analyze code"}
                  </Button>
                </>
              }
            >
              {metrics.text ? (
                <Markdown streaming={auditing}>{metrics.text}</Markdown>
              ) : (
                <p className="muted">{auditing ? "Reviewing…" : "Run the analysis to get a structured review."}</p>
              )}
            </Card>
          ) : (
            <Card
              title="Technical documentation"
              subtitle="Overview, functions, usage, implementation notes"
              icon={BookOpen}
              actions={
                <>
                  {ws.documentation && !documenting && (
                    <>
                      <Button size="sm" variant="ghost" icon={Copy} onClick={copyDocs}>
                        Copy
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={Download}
                        onClick={() => downloadText(`${slug(ws.projectName)}-docs.md`, ws.documentation)}
                      >
                        .md
                      </Button>
                    </>
                  )}
                  <Button size="sm" variant="primary" icon={Sparkles} onClick={document} loading={documenting}>
                    {ws.documentation ? "Regenerate" : "Generate docs"}
                  </Button>
                </>
              }
            >
              {ws.documentation ? (
                <Markdown streaming={documenting}>{ws.documentation}</Markdown>
              ) : (
                <p className="muted">{documenting ? "Writing…" : "Generate documentation for main.py."}</p>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
