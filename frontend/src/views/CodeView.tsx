import { Code2, Coffee, FileCode2, Hexagon, Play, Sparkles, Terminal, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { CodeEditor } from "../components/CodeEditor";
import { FileTree } from "../components/FileTree";
import { Button, Card, PageHeader, Pill } from "../components/ui";
import { errorText, postJson } from "../lib/api";
import { combineOutput } from "../lib/metrics";
import { LANGUAGES, LANGUAGE_IDS, applyChange, hasCode, payload, pickEntry } from "../lib/project";
import { useWorkbench } from "../lib/workbench";
import type { Language } from "../types";

const LANGUAGE_ICON: Record<Language, LucideIcon> = { python: FileCode2, javascript: Hexagon, java: Coffee };

export function CodeView() {
  const { ws, update, setFile, notify, proposeChange, health, canEdit } = useWorkbench();
  const [instruction, setInstruction] = useState("");
  const [generating, setGenerating] = useState(false);
  const [running, setRunning] = useState(false);
  const empty = Object.keys(ws.files).length === 0;
  const active = ws.activeFile in ws.files ? ws.activeFile : ws.entry in ws.files ? ws.entry : Object.keys(ws.files).sort()[0] ?? "";
  const lang = LANGUAGES[ws.language];
  const support = health.languages[ws.language];

  function startProject(language: Language) {
    const spec = LANGUAGES[language];
    update({ language, files: { [spec.entry]: spec.starter }, entry: spec.entry, activeFile: spec.entry });
  }

  async function generate() {
    if (!instruction.trim()) return;
    setGenerating(true);
    try {
      const data = await postJson("/generate-code", { instruction, ...payload(ws) });
      if (empty) {
        const files = applyChange({}, data.files);
        const entry = pickEntry(files, ws.language, lang.entry);
        update({ files, entry, activeFile: entry, output: "", outputMeta: null, testResults: null });
        notify(`Created ${Object.keys(files).length} file${Object.keys(files).length === 1 ? "" : "s"}.`, "success");
      } else {
        proposeChange({ title: `AI edit: “${instruction.slice(0, 80)}”`, files: data.files, deleted: data.deleted });
      }
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setGenerating(false);
    }
  }

  async function run() {
    setRunning(true);
    update({ output: "", outputMeta: null });
    try {
      const data = await postJson("/run-code", payload(ws));
      update({
        output: combineOutput(data),
        outputMeta: { returncode: data.returncode, time: data.execution_time ?? 0, sandbox: data.sandbox },
      });
    } catch (error) {
      update({ output: errorText(error), outputMeta: { returncode: -1, time: 0 } });
    } finally {
      setRunning(false);
    }
  }

  function createFile(path: string) {
    update({ files: { ...ws.files, [path]: "" }, activeFile: path });
  }

  function renameFile(from: string, to: string) {
    const files = { ...ws.files, [to]: ws.files[from] };
    delete files[from];
    update({ files, entry: ws.entry === from ? to : ws.entry, activeFile: to });
  }

  function deleteFile(path: string) {
    if (!window.confirm(`Delete ${path}?`)) return;
    const files = { ...ws.files };
    delete files[path];
    update({ files, entry: pickEntry(files, ws.language, ws.entry === path ? "" : ws.entry), activeFile: "" });
  }

  const meta = ws.outputMeta;

  return (
    <div className="view view-wide">
      <PageHeader
        icon={Code2}
        title="Code Studio"
        subtitle="Multi-file projects in Python, JavaScript or Java — the AI sees and edits the whole project."
        actions={
          !empty && (
            <>
              <Pill tone="accent">{lang.label}</Pill>
              {support && !support.run && <Pill tone="danger">runtime not installed</Pill>}
            </>
          )
        }
      />

      {empty && (
        <div className="language-picker">
          {LANGUAGE_IDS.map((id) => {
            const Icon = LANGUAGE_ICON[id];
            const available = health.languages[id]?.run ?? true;
            return (
              <button
                key={id}
                className={`language-card ${ws.language === id ? "active" : ""}`}
                onClick={() => update({ language: id, entry: LANGUAGES[id].entry })}
                id={`language-${id}`}
              >
                <Icon size={22} />
                <strong>{LANGUAGES[id].label}</strong>
                <span>
                  {LANGUAGES[id].framework} tests{available ? "" : " · not installed on server"}
                </span>
              </button>
            );
          })}
          <Button icon={FileCode2} onClick={() => startProject(ws.language)} id="start-empty-btn">
            Start with an empty {LANGUAGES[ws.language].entry}
          </Button>
        </div>
      )}

      <div className="prompt-bar">
        <Sparkles size={18} className="prompt-icon" />
        <textarea
          id="instruction-input"
          rows={2}
          placeholder={
            empty
              ? `Describe the ${lang.label} program to create — the AI can split it into several files…`
              : "Describe a change to the project, e.g. “move validation into its own module”"
          }
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) generate();
          }}
        />
        <div className="prompt-actions">
          <Button
            id="generate-code-btn"
            variant="primary"
            icon={Sparkles}
            onClick={generate}
            loading={generating}
            disabled={!instruction.trim() || !canEdit}
            title={canEdit ? undefined : "View-only access"}
          >
            {empty ? "Generate" : "Propose change"}
          </Button>
          <span className="kbd-hint">Ctrl + Enter</span>
        </div>
      </div>

      {!empty && (
        <div className="ide">
          <FileTree
            files={ws.files}
            language={ws.language}
            entry={ws.entry}
            active={active}
            readOnly={!canEdit}
            onOpen={(path) => update({ activeFile: path })}
            onCreate={createFile}
            onRename={renameFile}
            onDelete={deleteFile}
            onSetEntry={(path) => update({ entry: path })}
          />
          <CodeEditor
            filename={active}
            value={ws.files[active] ?? ""}
            onChange={(content) => active && setFile(active, content)}
            height={500}
            readOnly={!canEdit}
            actions={
              <Button
                size="sm"
                variant="success"
                icon={Play}
                id="run-code-btn"
                onClick={run}
                loading={running}
                disabled={!hasCode(ws)}
                title={`Runs ${ws.entry}`}
              >
                Run {ws.entry}
              </Button>
            }
          />
        </div>
      )}

      {!empty && (
        <Card
          title="Console"
          icon={Terminal}
          actions={
            meta && (
              <>
                {meta.sandbox && <Pill tone="info">{meta.sandbox === "container" ? "sandbox container" : "local sandbox"}</Pill>}
                <Pill tone={meta.returncode === 0 ? "success" : "danger"}>exit {meta.returncode}</Pill>
                <Pill>{meta.time}s</Pill>
              </>
            )
          }
          flush
        >
          <pre id="output-pre" className={`console ${meta && meta.returncode !== 0 ? "console-error" : ""}`}>
            {running ? "Running…" : ws.output || `Output of ${ws.entry} will appear here.`}
          </pre>
        </Card>
      )}
    </div>
  );
}
