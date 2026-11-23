import { streamEvents } from "./api";

export type ExtractProgress = { window: number; total: number; found: number; skipped: number };
export type ExtractResult = { requirements: string; count: number; truncated: boolean; skipped_windows: number };

/**
 * Extract numbered requirements from an uploaded SRS, reporting progress per
 * section of the document. Aborting the signal stops the work on the server too.
 */
export async function extractRequirements(
  source: string,
  onProgress: (progress: ExtractProgress) => void,
  signal?: AbortSignal,
): Promise<ExtractResult> {
  let result: ExtractResult | null = null;
  let failure = "";
  let skipped = 0;
  await streamEvents(
    "/stream/extract-requirements",
    { source },
    (event) => {
      if (event.type === "start") {
        skipped = event.skipped;
        onProgress({ window: 0, total: event.windows, found: 0, skipped });
      } else if (event.type === "progress") {
        onProgress({ window: event.window, total: event.total, found: event.found, skipped });
      } else if (event.type === "result") {
        result = event as ExtractResult;
      } else if (event.type === "error") {
        failure = event.detail;
      }
    },
    signal,
  );
  if (failure) throw new Error(failure);
  if (!result) throw new Error("Extraction ended unexpectedly.");
  return result;
}

export function progressLabel(progress: ExtractProgress | null): string {
  if (!progress) return "Starting…";
  if (progress.total === 0) return "No requirement text found";
  return `Reading ${progress.window}/${progress.total} · ${progress.found} found`;
}
