import assert from "node:assert/strict";
import test from "node:test";

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

function renderMarkdown(content) {
  return renderToStaticMarkup(
    createElement(
      ReactMarkdown,
      {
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
        ],
        skipHtml: true,
        disallowedElements: ["img"],
      },
      content,
    ),
  );
}

const expressions = [
  {
    name: "absolute values",
    latex: String.raw`\ln\lvert x\rvert+C`,
  },
  {
    name: "vector norms",
    latex: String.raw`\lVert v\rVert`,
  },
  {
    name: "conditional probability",
    latex: String.raw`P(A\mid B)`,
  },
  {
    name: "determinants",
    latex: String.raw`\begin{vmatrix}1&2\\3&4\end{vmatrix}`,
  },
  {
    name: "divisibility",
    latex: String.raw`a\mid b`,
  },
  {
    name: "set-builder notation",
    latex: String.raw`\{x\mid x>0\}`,
  },
];

for (const { name, latex } of expressions) {
  test(`renders ${name} without breaking Markdown table columns`, () => {
    const markdown = [
      "| Notation | Formula | Result |",
      "| --- | --- | --- |",
      `| ${name} | $${latex}$ | intact |`,
    ].join("\n");

    const html = renderMarkdown(markdown);

    const escapedLatex = latex
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;");

    assert.equal(html.match(/<th>/g)?.length, 3);
    assert.equal(html.match(/<td>/g)?.length, 3);
    assert.ok(html.includes("<td>intact</td>"));
    assert.ok(html.includes('class="katex"'));
    assert.ok(
      html.includes(
        `<annotation encoding="application/x-tex">${escapedLatex}</annotation>`,
      ),
    );
    assert.doesNotMatch(html, /katex-error/);
  });
}

test("preserves literal mathematical vertical bars outside tables", () => {
  const html = renderMarkdown(String.raw`The result is $\ln|x|+C$.`);

  assert.ok(html.includes('class="katex"'));
  assert.ok(
    html.includes(
      String.raw`<annotation encoding="application/x-tex">\ln|x|+C</annotation>`,
    ),
  );
  assert.doesNotMatch(html, /katex-error/);
});

test("preserves ordinary Markdown tables", () => {
  const markdown = [
    "| Algorithm | Complexity |",
    "| --- | --- |",
    "| Binary search | $O(\\log n)$ |",
    "| Linear search | $O(n)$ |",
  ].join("\n");

  const html = renderMarkdown(markdown);

  assert.equal(html.match(/<th>/g)?.length, 2);
  assert.equal(html.match(/<td>/g)?.length, 4);
  assert.equal(html.match(/class="katex"/g)?.length, 2);
  assert.doesNotMatch(html, /katex-error/);
});

test("preserves escaped pipes inside table code spans", () => {
  const markdown = [
    "| Language | Expression |",
    "| --- | --- |",
    "| JavaScript | `a \\| b` |",
  ].join("\n");

  const html = renderMarkdown(markdown);

  assert.equal(html.match(/<td>/g)?.length, 2);
  assert.ok(html.includes("<code>a | b</code>"));
});
