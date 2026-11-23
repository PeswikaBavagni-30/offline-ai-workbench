import { Download, FileBarChart, Gauge, Printer, ShieldAlert } from "lucide-react";
import { Markdown } from "../components/Markdown";
import { Button, Card, EmptyState, Notice, PageHeader, Stat } from "../components/ui";
import { downloadText, slug } from "../lib/download";
import { formatPercent } from "../lib/metrics";
import { buildReportMarkdown } from "../lib/report";
import { hasCode } from "../lib/project";
import { useWorkbench } from "../lib/workbench";

export function ReportView() {
  const { ws, runFullAnalysis, fullAnalysisRunning } = useWorkbench();
  const report = ws.report;
  const markdown = buildReportMarkdown(ws);

  return (
    <div className="view">
      <PageHeader
        icon={FileBarChart}
        title="Project Report"
        subtitle="One-click audit of tests, coverage, security, traceability and docs — export it as PDF or Markdown."
        actions={
          <>
            <Button
              variant="ghost"
              icon={Download}
              onClick={() => downloadText(`${slug(ws.projectName)}-report.md`, markdown)}
              disabled={!hasCode(ws)}
            >
              Markdown
            </Button>
            <Button variant="ghost" icon={Printer} onClick={() => window.print()} disabled={!hasCode(ws)}>
              Print / PDF
            </Button>
            <Button variant="primary" icon={Gauge} onClick={runFullAnalysis} loading={fullAnalysisRunning} disabled={!hasCode(ws)}>
              {report ? "Re-run analysis" : "Run full analysis"}
            </Button>
          </>
        }
      />

      {!report ? (
        <Card>
          <EmptyState
            icon={Gauge}
            title={hasCode(ws) ? "No analysis yet" : "No code yet"}
            text={
              hasCode(ws)
                ? "Full analysis runs your code and tests, reviews security, traces requirements and writes docs."
                : "Create code in Code Studio or Auto Build, then come back for the report."
            }
            action={
              hasCode(ws) && (
                <Button variant="primary" icon={Gauge} onClick={runFullAnalysis} loading={fullAnalysisRunning}>
                  Run full analysis
                </Button>
              )
            }
          />
        </Card>
      ) : (
        <>
          <div className={`verdict ${report.summary.includes("production ready") ? "verdict-ok" : "verdict-warn"}`}>
            {report.summary.includes("production ready") ? <Gauge size={20} /> : <ShieldAlert size={20} />}
            <div>
              <strong>{report.summary}</strong>
              <span>
                {report.generated_at ? `Analyzed ${new Date(report.generated_at).toLocaleString()}` : "Latest analysis"}
              </span>
            </div>
          </div>

          <div className="stat-grid stat-grid-lg">
            <Stat
              label="Tests passed"
              value={report.tests_total ? `${report.tests_passed}/${report.tests_total}` : "—"}
              hint={report.tests_total ? `${formatPercent(report.pass_rate_percent)} pass rate` : "No tests run"}
              progress={report.pass_rate_percent}
              tone={report.tests_total && report.tests_passed === report.tests_total ? "success" : "warning"}
            />
            <Stat label="Line coverage" value={formatPercent(report.coverage_percent)} progress={report.coverage_percent} hint="Measured by pytest-cov" />
            <Stat
              label="Security warnings"
              value={report.security_warnings}
              tone={report.security_warnings ? "danger" : "success"}
              hint={report.metrics_from_ai ? "Static checks + AI review" : "Static checks only"}
            />
            <Stat label="Quality issues" value={report.quality_issues} tone={report.quality_issues ? "warning" : "success"} />
            <Stat
              label="Requirements covered"
              value={report.requirements_total ? `${report.requirements_covered}/${report.requirements_total}` : "—"}
              progress={report.requirements_total ? (report.requirements_covered / report.requirements_total) * 100 : null}
              hint={report.requirements_partial ? `${report.requirements_partial} partially covered` : undefined}
            />
            <Stat label="Documentation" value={report.documentation_generated ? "Generated" : "Missing"} tone={report.documentation_generated ? "success" : "warning"} />
          </div>

          {report.notes?.length > 0 && (
            <Notice tone="warning">
              {report.notes.map((note) => (
                <div key={note}>{note}</div>
              ))}
            </Notice>
          )}
        </>
      )}

      {hasCode(ws) && (
        <Card title="Report preview" subtitle="This is exactly what gets exported" icon={FileBarChart}>
          <div className="report-preview">
            <Markdown>{markdown}</Markdown>
          </div>
        </Card>
      )}

      {/* Rendered only for window.print(): see @media print in App.css */}
      <div className="print-report">
        <Markdown>{markdown}</Markdown>
      </div>
    </div>
  );
}
