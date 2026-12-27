"use client";
import { Check, Copy } from "lucide-react";
import { memo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

export function useCopy() {
  const [copied, set] = useState(false);
  const copy = async (text: string) => { await navigator.clipboard.writeText(text); set(true); setTimeout(() => set(false), 1600); };
  return { copied, copy };
}

function Code({ children }: { children?: React.ReactNode }) {
  const ref = useRef<HTMLPreElement>(null);
  const { copied, copy } = useCopy();
  return (
    <div className="relative rounded-md bg-desk">
      <button type="button" onClick={() => copy(ref.current?.innerText ?? "")} className="absolute top-1.5 right-1.5 inline-flex min-h-9 items-center gap-1.5 rounded-md bg-desk px-2.5 text-base font-medium text-soft hover:text-ink [&_svg]:size-4">{copied ? <><Check />Copied</> : <><Copy />Copy</>}</button>
      <pre ref={ref} tabIndex={0} className="code overflow-x-auto p-4 pr-24">{children}</pre>
    </div>
  );
}

/** Raw HTML is never rendered. Images are dropped: a hostile document could use one to send data out. */
export const Markdown = memo(function Markdown({ text, writing }: { text: string; writing?: boolean }) {
  return (
    <div className={`prose max-w-[68ch] ${writing ? "[&>:last-child]:after:ml-0.5 [&>:last-child]:after:inline-block [&>:last-child]:after:h-[1.05em] [&>:last-child]:after:w-[0.5ch] [&>:last-child]:after:bg-pen [&>:last-child]:after:align-text-bottom" : ""}`}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        components={{
          pre: Code, img: ({ alt }) => <em>[image left out{alt ? `: ${alt}` : ""}]</em>,
          a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}</a>,
          table: ({ children }) => <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table"><table>{children}</table></div>,
        }}>{text}</ReactMarkdown>
    </div>
  );
});
