import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

/** Renders AI output (docs, reviews, traceability tables) as formatted Markdown. */
export function Markdown({ children, streaming = false }: { children: string; streaming?: boolean }) {
  return (
    <div className={`markdown ${streaming ? "is-streaming" : ""}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{children}</ReactMarkdown>
    </div>
  );
}
