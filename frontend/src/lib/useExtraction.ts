import { useRef, useState } from "react";
import { errorText, isAbort } from "./api";
import { extractRequirements, progressLabel, type ExtractProgress } from "./extract";
import { useWorkbench } from "./workbench";

/** Requirement extraction with live progress and a Stop button (shared by two pages). */
export function useExtraction() {
  const { ws, update, notify } = useWorkbench();
  const [extracting, setExtracting] = useState(false);
  const [progress, setProgress] = useState<ExtractProgress | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  async function start(confirmReplace = true) {
    if (confirmReplace && ws.requirements.trim()
      && !window.confirm("Replace the current requirements with ones extracted from the SRS?")) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setExtracting(true);
    setProgress(null);
    try {
      const data = await extractRequirements(ws.srsFilename, setProgress, controller.signal);
      if (!data.count) {
        notify("No requirements were found in the document.", "info");
        return;
      }
      update({ requirements: data.requirements });
      notify(
        `Extracted ${data.count} requirements` +
          (data.truncated ? " (very long document: the first part was read)" : "") + ".",
        "success",
      );
    } catch (error) {
      notify(isAbort(error) ? "Extraction stopped." : errorText(error), isAbort(error) ? "info" : "error");
    } finally {
      setExtracting(false);
      abortRef.current = null;
    }
  }

  return {
    extracting,
    label: progressLabel(progress),
    start,
    stop: () => abortRef.current?.abort(),
  };
}
