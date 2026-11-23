import { Bot, FileSearch, FileText, FileUp, Send, Square, Table2, UploadCloud, User } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Card, EmptyState, PageHeader, Pill } from "../components/ui";
import { apiFetch, errorText, streamText } from "../lib/api";
import { countRequirements, parseTraceability } from "../lib/metrics";
import { payload } from "../lib/project";
import { useExtraction } from "../lib/useExtraction";
import { useWorkbench } from "../lib/workbench";

type Message = { role: "user" | "assistant"; text: string; sources?: string[] };

export function RequirementsView() {
  const { ws, update, notify } = useWorkbench();
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const extraction = useExtraction();
  const [tracing, setTracing] = useState(false);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [asking, setAsking] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  async function upload(file: File) {
    setUploading(true);
    const form = new FormData();
    form.append("file", file);
    try {
      const data = await apiFetch("/upload-srs", { method: "POST", body: form });
      update({ srsFilename: data.filename });
      notify(`“${data.filename}” indexed locally (${data.chunks} chunks).`, "success");
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setUploading(false);
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) upload(file);
  }

  async function traceability() {
    setTracing(true);
    update({ traceability: "" });
    try {
      await streamText(
        "/stream/generate-traceability",
        { requirements: ws.requirements, ...payload(ws) },
        (text) => update({ traceability: text }),
      );
    } catch (error) {
      notify(errorText(error), "error");
    } finally {
      setTracing(false);
    }
  }

  async function ask() {
    const text = question.trim();
    if (!text || asking) return;
    setQuestion("");
    setAsking(true);
    setMessages((prev) => [...prev, { role: "user", text }, { role: "assistant", text: "" }]);
    const setAnswer = (answer: string, sources?: string[]) =>
      setMessages((prev) => [...prev.slice(0, -1), { role: "assistant", text: answer, sources }]);
    try {
      const { text: answer, headers } = await streamText(
        "/stream/ask",
        { question: text, source: ws.srsFilename },
        (partial) => setAnswer(partial),
      );
      let sources: string[] = [];
      try {
        sources = JSON.parse(decodeURIComponent(headers.get("X-Sources") || "[]"));
      } catch {
        sources = [];
      }
      setAnswer(answer, sources);
    } catch (error) {
      setAnswer(`⚠️ ${errorText(error)}`);
    } finally {
      setAsking(false);
    }
  }

  const reqCount = countRequirements(ws.requirements);
  const trace = parseTraceability(ws.traceability);

  return (
    <div className="view">
      <PageHeader
        icon={FileText}
        title="Requirements & SRS"
        subtitle="Upload your specification, extract testable requirements, and trace them to code and tests."
      />

      <div className="grid-2">
        <Card title="SRS document" subtitle="PDF, Markdown or text · indexed locally in ChromaDB" icon={FileUp}>
          <input
            ref={fileInput}
            type="file"
            id="srs-upload"
            accept=".pdf,.txt,.md"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) upload(file);
            }}
          />
          <button
            className={`dropzone ${dragging ? "dragging" : ""}`}
            onClick={() => fileInput.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            disabled={uploading}
          >
            <UploadCloud size={28} />
            <strong>{uploading ? "Uploading & indexing…" : "Drop your SRS here or click to browse"}</strong>
            <span>Re-uploading a file replaces its previous version</span>
          </button>
          {ws.srsFilename && (
            <div className="file-row">
              <FileText size={16} />
              <span>{ws.srsFilename.split("/").pop()}</span>
              <Pill tone="success">indexed</Pill>
              {extraction.extracting ? (
                <>
                  <Pill tone="accent">{extraction.label}</Pill>
                  <Button size="sm" variant="danger" icon={Square} onClick={extraction.stop}>
                    Stop
                  </Button>
                </>
              ) : (
                <Button size="sm" variant="primary" icon={FileSearch} onClick={() => extraction.start()} id="extract-btn">
                  Extract requirements
                </Button>
              )}
            </div>
          )}
        </Card>

        <Card
          title="Requirements"
          subtitle={reqCount ? `${reqCount} requirements` : "One per line, ideally with REQ-IDs"}
          icon={FileSearch}
          actions={
            <Button
              id="generate-traceability-btn"
              size="sm"
              variant="primary"
              icon={Table2}
              onClick={traceability}
              loading={tracing}
              disabled={!ws.requirements.trim()}
            >
              Trace
            </Button>
          }
        >
          <textarea
            className="textarea mono"
            rows={9}
            value={ws.requirements}
            onChange={(e) => update({ requirements: e.target.value })}
            placeholder={"REQ-001: The system must divide two numbers.\nREQ-002: The system must handle division by zero."}
          />
        </Card>
      </div>

      {(ws.traceability || tracing) && (
        <Card
          title="Traceability matrix"
          icon={Table2}
          actions={
            trace.total > 0 && (
              <>
                <Pill tone="success">{trace.covered} covered</Pill>
                {trace.partial > 0 && <Pill tone="warning">{trace.partial} partial</Pill>}
                {trace.notCovered > 0 && <Pill tone="danger">{trace.notCovered} not covered</Pill>}
              </>
            )
          }
        >
          {ws.traceability ? <Markdown streaming={tracing}>{ws.traceability}</Markdown> : <p className="muted">Mapping…</p>}
        </Card>
      )}

      <Card
        title="Ask your SRS"
        subtitle={ws.srsFilename ? `Answers come only from “${ws.srsFilename.split("/").pop()}”` : "Upload an SRS to start asking questions"}
        icon={Bot}
        className="chat-card"
      >
        <div className="chat">
          {messages.length === 0 ? (
            <EmptyState
              icon={Bot}
              title="Ask anything about the specification"
              text="For example: “What are the security requirements?” or “Which user roles exist?”"
            />
          ) : (
            messages.map((message, index) => (
              <div key={index} className={`bubble bubble-${message.role}`}>
                <div className="bubble-avatar">{message.role === "user" ? <User size={14} /> : <Bot size={14} />}</div>
                <div className="bubble-content">
                  {message.role === "assistant" ? (
                    message.text ? (
                      <Markdown streaming={asking && index === messages.length - 1}>{message.text}</Markdown>
                    ) : (
                      <span className="typing">
                        <i />
                        <i />
                        <i />
                      </span>
                    )
                  ) : (
                    <p>{message.text}</p>
                  )}
                  {message.sources && message.sources.length > 0 && (
                    <div className="bubble-sources">Source: {message.sources.join(", ")}</div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
        <div className="chat-input">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask()}
            placeholder="Ask about requirements, edge cases or architecture…"
          />
          <Button variant="primary" icon={Send} onClick={ask} loading={asking} disabled={!question.trim()}>
            Ask
          </Button>
        </div>
      </Card>
    </div>
  );
}
