import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";

import AssistantCodeBlock from "./AssistantCodeBlock";
import { assistantMarkdownOptions } from "./assistant-markdown-options.mjs";
import styles from "./AssistantMarkdown.module.css";

type AssistantMarkdownProps = {
  content: string;
  citationMarkers?: ReactNode;
};

function normalizeMathDelimiters(content: string): string {
  // Preserve fenced code blocks, inline code, and escaped backslashes.
  const tokens =
    /(^[ \t]*(`{3,})[^\r\n]*(?:\r?\n|$)[\s\S]*?(?:^[ \t]*\2`*[ \t]*\r?$|(?![\s\S])))|(^[ \t]*(~{3,})[^\r\n]*(?:\r?\n|$)[\s\S]*?(?:^[ \t]*\4~*[ \t]*\r?$|(?![\s\S])))|(`+)[\s\S]*?\5(?!`)|\\\\|\\\(([^\r\n]+?)\\\)|\\\[([\s\S]+?)\\\]/gm;

  return content.replace(
    tokens,
    (
      match,
      _backtickFence,
      _backtickMarker,
      _tildeFence,
      _tildeMarker,
      _codeMarker,
      inline,
      display,
    ) => {
      if (inline !== undefined) return `$${inline.trim()}$`;
      if (display !== undefined) return `\n\n$$\n${display.trim()}\n$$\n\n`;

      return match;
    },
  );
}

export default function AssistantMarkdown({
  content,
  citationMarkers,
}: AssistantMarkdownProps) {
  return (
    <div
      className={[
        styles.root,
        "min-w-0 space-y-2 leading-relaxed [overflow-wrap:anywhere]",
        "[&_h1]:text-lg [&_h1]:font-semibold",
        "[&_h2]:text-base [&_h2]:font-semibold",
        "[&_h3]:text-sm [&_h3]:font-semibold",
        "[&_h4]:font-semibold [&_h5]:font-semibold [&_h6]:font-semibold",
        "[&_strong]:font-semibold",
        "[&_ul]:list-disc [&_ul]:space-y-1 [&_ul]:pl-5",
        "[&_ol]:list-decimal [&_ol]:space-y-1 [&_ol]:pl-5",
        "[&_blockquote]:border-l-2 [&_blockquote]:border-border",
        "[&_blockquote]:pl-3 [&_blockquote]:text-muted-foreground",
        "[&_a]:text-primary [&_a]:underline [&_a]:underline-offset-2",
        "[&_hr]:my-3 [&_hr]:border-border",
        "[&_code]:rounded [&_code]:bg-background/70",
        "[&_code]:px-1 [&_code]:py-0.5 [&_code]:text-xs",
        "[&_pre]:overflow-x-auto",
        "[&_pre]:bg-background [&_pre]:p-3",
        "[&_pre_code]:bg-transparent [&_pre_code]:p-0",
        "[&_table]:w-full [&_table]:border-collapse",
        "[&_th]:border [&_th]:border-border [&_th]:bg-background",
        "[&_th]:p-2 [&_th]:text-left [&_th]:font-semibold",
        "[&_td]:border [&_td]:border-border [&_td]:p-2",
        "[&_.katex-display]:overflow-x-auto",
        "[&_.katex-display]:overflow-y-hidden",
        "[&_.katex-display]:py-2",
        "[&_.katex-display>.katex]:w-max",
        "[&_.katex-display>.katex]:min-w-full",
        "[&_.katex]:text-[1.05em]",
        "[&_.katex]:[overflow-wrap:normal]",
      ].join(" ")}
    >
      <ReactMarkdown
        {...assistantMarkdownOptions}
        components={{
          pre: AssistantCodeBlock,
          table: ({ children }) => (
            <div className="max-w-full overflow-x-auto">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {normalizeMathDelimiters(content)}
      </ReactMarkdown>

      {citationMarkers && (
        <span className={styles.citationMarkers}>{citationMarkers}</span>
      )}
    </div>
  );
}
