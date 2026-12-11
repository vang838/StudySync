import assert from "node:assert/strict";
import test from "node:test";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ReactMarkdown from "react-markdown";

import { assistantMarkdownOptions } from "../components/assistant/assistant-markdown-options.mjs";

function renderMarkdown(content) {
  return renderToStaticMarkup(
    createElement(ReactMarkdown, assistantMarkdownOptions, content),
  );
}

function fencedCode(language, source) {
  return ["```" + language, source, "```"].join("\n");
}

const examples = [
  {
    language: "python",
    source: "def square(x):\n    return x * x",
  },
  {
    language: "javascript",
    source: "const value = 42;",
  },
  {
    language: "typescript",
    source: "const value: number = 42;",
  },
  {
    language: "java",
    source: "public class Example {}",
  },
  {
    language: "sql",
    source: "SELECT name FROM students;",
  },
  {
    language: "bash",
    source: 'echo "Hello"',
  },
];

for (const { language, source } of examples) {
  test(`highlights ${language} code blocks`, () => {
    const html = renderMarkdown(fencedCode(language, source));

    assert.match(html, /<pre><code[^>]*>/);
    assert.ok(html.includes(`language-${language}`));
    assert.match(html, /<span class="hljs-[^"]+"/);
  });
}

test("preserves code indentation and line breaks", () => {
  const source = "def square(x):\n    return x * x";
  const html = renderMarkdown(fencedCode("python", source));

  const code = html.match(/<pre><code[^>]*>([\s\S]*?)<\/code><\/pre>/)?.[1];

  assert.ok(code);
  assert.equal(code.replace(/<[^>]+>/g, ""), `${source}\n`);
});

test("preserves code blocks without language identifiers", () => {
  const html = renderMarkdown(fencedCode("", "const value = 42;"));

  assert.ok(html.includes("<pre><code>const value = 42;\n</code></pre>"));
  assert.doesNotMatch(html, /hljs-/);
});

test("preserves unsupported languages without throwing", () => {
  const html = renderMarkdown(
    fencedCode("unsupported-language", "example content"),
  );

  assert.ok(html.includes("example content"));
  assert.doesNotMatch(html, /<span class="hljs-/);
});

test("does not highlight explicitly plain-text output", () => {
  const html = renderMarkdown(fencedCode("text", "const value = 42;"));

  assert.ok(html.includes("const value = 42;"));
  assert.doesNotMatch(html, /hljs-/);
});

test("preserves ordinary inline code", () => {
  const html = renderMarkdown("Use `print(value)` to display the result.");

  assert.ok(html.includes("<code>print(value)</code>"));
  assert.doesNotMatch(html, /hljs-/);
});

test("preserves mathematics, tables, and syntax highlighting together", () => {
  const markdown = [
    "Binary search has complexity $O(\\log n)$.",
    "",
    "$$",
    "T(n)=O(\\log n)",
    "$$",
    "",
    "| Algorithm | Complexity |",
    "| --- | --- |",
    "| Binary search | $O(\\log n)$ |",
    "",
    fencedCode("python", "def search(items):\n    return items"),
  ].join("\n");

  const html = renderMarkdown(markdown);

  assert.match(html, /class="katex"/);
  assert.match(html, /class="katex-display"/);
  assert.match(html, /<table>/);
  assert.match(html, /<span class="hljs-keyword"/);
  assert.equal(html.match(/<td>/g)?.length, 2);
  assert.doesNotMatch(html, /katex-error/);
});

test("renders HTML source as code rather than executable markup", () => {
  const html = renderMarkdown(fencedCode("html", "<script>alert(1)</script>"));

  assert.match(html, /<pre><code[^>]*>/);
  assert.ok(html.includes("&lt;"));
  assert.doesNotMatch(html, /<script(?:\s|>)/);
});
