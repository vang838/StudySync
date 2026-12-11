import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";

/** @type {Pick<import("react-markdown").Options, "remarkPlugins" | "rehypePlugins" | "skipHtml" | "disallowedElements">} */
export const assistantMarkdownOptions = {
  remarkPlugins: [remarkGfm, remarkMath],
  rehypePlugins: [
    [
      rehypeKatex,
      {
        trust: false,
        maxSize: 10,
        maxExpand: 1000,
      },
    ],
    [
      rehypeHighlight,
      {
        detect: false,
        plainText: ["text", "txt", "plain", "plaintext", "output", "console"],
      },
    ],
  ],
  skipHtml: true,
  disallowedElements: ["img"],
};
