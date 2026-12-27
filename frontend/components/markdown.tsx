import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

/** Turns "[E1]" and "[E1, E2]" into links to the evidence strips below the answer. */
export function linkEvidence(text: string, scope: string): string {
  return text.replace(/\[(E\d+(?:\s*,\s*E\d+)*)\]/g, (_, ids: string) =>
    ids
      .split(/\s*,\s*/)
      .map((id) => `[${id}](#${scope}-${id})`)
      .join(" "),
  );
}

/** Safe Markdown: raw HTML is not rendered, and images are dropped so that none is loaded remotely. */
export function Markdown({ text, scope }: { text: string; scope?: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        disallowedElements={["img"]}
        components={{
          a: ({ href, children }) => {
            const evidence = scope !== undefined && href?.startsWith(`#${scope}-`);
            return (
              <a
                href={href}
                rel="noreferrer"
                className={
                  evidence
                    ? "rounded-sm bg-evidence px-1 font-mono text-xs no-underline hover:underline"
                    : "text-accent underline"
                }
              >
                {children}
              </a>
            );
          },
        }}
      >
        {scope === undefined ? text : linkEvidence(text, scope)}
      </ReactMarkdown>
    </div>
  );
}
