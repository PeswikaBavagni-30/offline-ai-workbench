/** Unique REQ-IDs if present, otherwise meaningful non-heading lines (mirrors the backend). */
export function countRequirements(text: string): number {
  const ids = new Set(Array.from(text.matchAll(/\bREQ[-_ ]?(\d+)\b/gi), (m) => Number(m[1])));
  if (ids.size > 0) return ids.size;
  return text
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l.length > 8 && !l.startsWith("#") && !l.startsWith("|-") && !l.startsWith("---"))
    .length;
}

export type TraceSummary = { total: number; covered: number; partial: number; notCovered: number };

/** Count traceability rows by status. "Partially/Not Covered" are NOT counted as covered. */
export function parseTraceability(markdown: string): TraceSummary {
  const counts = { total: 0, covered: 0, partial: 0, notCovered: 0 };
  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    if (!line.startsWith("|")) continue;
    const cells = line.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
    if (cells.every((c) => /^[-: ]*$/.test(c))) continue;
    const status = cells[cells.length - 1].toLowerCase().replace(/[^a-z ]/g, "").trim();
    if (status === "covered" || status === "fully covered") counts.covered++;
    else if (status.startsWith("partial")) counts.partial++;
    else if (status.startsWith("not") || status === "uncovered") counts.notCovered++;
    else continue;
    counts.total++;
  }
  return counts;
}

/** Split the "METRICS: security_issues=N; quality_issues=M" line off an AI review. */
export function extractAnalysisMetrics(report: string): {
  text: string;
  security: number | null;
  quality: number | null;
} {
  const match = report.match(
    /^\s*METRICS:\s*security_issues\s*=\s*(\d+)\s*[;,]\s*quality_issues\s*=\s*(\d+)\s*$/im,
  );
  if (!match || match.index === undefined) return { text: report, security: null, quality: null };
  const text = (report.slice(0, match.index) + report.slice(match.index + match[0].length)).trim();
  return { text, security: Number(match[1]), quality: Number(match[2]) };
}

export function formatPercent(value: number | null | undefined): string {
  return value === null || value === undefined ? "N/A" : `${value}%`;
}

export function combineOutput(data: { output?: string; error?: string }): string {
  const parts = [data.output?.trimEnd(), data.error?.trimEnd()].filter(Boolean);
  return parts.length ? parts.join("\n\n") : "Program completed successfully (no output).";
}

export function lineCount(text: string): number {
  return text ? text.split("\n").length : 0;
}
