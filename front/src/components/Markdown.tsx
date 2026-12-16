"use client";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useState } from "react";

function Code({ children, className }: { children?: React.ReactNode; className?: string }) {
  const [done, setDone] = useState(false);
  const text = String(children ?? "").replace(/\n$/, "");
  const lang = /language-(\w+)/.exec(className ?? "")?.[1];
  if (!lang && !text.includes("\n")) return <code className="inline">{children}</code>;
  return (
    <div className="codeblock">
      <div className="codehead"><span>{lang ?? "text"}</span>
        <button onClick={() => { navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1200); }}>{done ? "Copied" : "Copy"}</button>
      </div>
      <pre><code>{text}</code></pre>
    </div>
  );
}

/** react-markdown drops raw HTML. A model that emits tag-like text (or leaked tool-call markup) would then render as
 *  NOTHING, leaving a blank gap. Turn every raw-HTML node back into plain text so whatever the model said is visible. */
type Node = { type: string; value?: string; children?: Node[] };
const htmlAsText = () => (tree: Node) => { const walk = (n: Node) => { if (n.type === "html") n.type = "text"; n.children?.forEach(walk); }; walk(tree); };

export default function Markdown({ text }: { text: string }) {
  return (
    <div className="md">
      <ReactMarkdown remarkPlugins={[remarkGfm, htmlAsText]} components={{
        code: Code as never, pre: ({ children }) => <>{children}</>,
        a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a>,
      }}>{text}</ReactMarkdown>
    </div>
  );
}
