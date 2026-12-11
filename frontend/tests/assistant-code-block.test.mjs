import assert from "node:assert/strict";
import test from "node:test";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ReactMarkdown from "react-markdown";

import { getCodeBlockDetails } from "../components/assistant/assistant-code-block.mjs";
import { assistantMarkdownOptions } from "../components/assistant/assistant-markdown-options.mjs";

function fencedCode(language, source) {
  return ["```" + language, source, "```"].join("\n");
}

function extractCodeBlocks(content) {
  const blocks = [];

  const html = renderToStaticMarkup(
    createElement(
      ReactMarkdown,
      {
        ...assistantMarkdownOptions,
        components: {
          pre: ({ node, children }) => {
            const details = getCodeBlockDetails(node);

            if (details) blocks.push(details);

            return createElement("pre", null, children);
          },
        },
      },
      content,
    ),
  );

  return { blocks, html };
}

test("extracts language and source from highlighted code", () => {
  const source = "def square(x):\n    return x * x";
  const { blocks, html } = extractCodeBlocks(fencedCode("python", source));

  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].language, "python");
  assert.equal(blocks[0].source, `${source}\n`);
  assert.match(html, /hljs-keyword/);
});

test("preserves special characters and original whitespace", () => {
  const source = [
    "if (a < b && b > 0) {",
    '    console.log("<example> & value");',
    "}",
  ].join("\n");

  const { blocks } = extractCodeBlocks(fencedCode("javascript", source));

  assert.equal(blocks[0].source, `${source}\n`);
});

test("uses a plain-text label for unlabeled code blocks", () => {
  const { blocks } = extractCodeBlocks(fencedCode("", "example output"));

  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].language, "Plain text");
  assert.equal(blocks[0].source, "example output\n");
});

test("preserves unsupported programming languages", () => {
  const { blocks } = extractCodeBlocks(
    fencedCode("unsupported-language", "example source"),
  );

  assert.equal(blocks.length, 1);
  assert.equal(blocks[0].language, "unsupported-language");
  assert.equal(blocks[0].source, "example source\n");
});

test("extracts multiple code blocks independently", () => {
  const markdown = [
    fencedCode("python", "print(42)"),
    "",
    fencedCode("javascript", "console.log(42);"),
  ].join("\n");

  const { blocks } = extractCodeBlocks(markdown);

  assert.equal(blocks.length, 2);

  assert.deepEqual(blocks[0], {
    language: "python",
    source: "print(42)\n",
  });

  assert.deepEqual(blocks[1], {
    language: "javascript",
    source: "console.log(42);\n",
  });
});

test("does not treat inline code or equations as copyable code blocks", () => {
  const markdown = [
    "Use `print(x)` with $x^2$.",
    "",
    "$$",
    "\\frac{x^3}{3}+C",
    "$$",
  ].join("\n");

  const { blocks, html } = extractCodeBlocks(markdown);

  assert.equal(blocks.length, 0);
  assert.match(html, /<code>print\(x\)<\/code>/);
  assert.match(html, /class="katex"/);
  assert.match(html, /class="katex-display"/);
});

test("returns no code details for a missing syntax tree node", () => {
  assert.equal(getCodeBlockDetails(undefined), null);
});
