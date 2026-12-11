import assert from "node:assert/strict";
import test from "node:test";

import { getDocumentPreviewKind } from "../components/documents/document-preview.mts";

test("recognizes valid PDF previews", () => {
  assert.equal(
    getDocumentPreviewKind("homework.pdf", "application/pdf"),
    "pdf",
  );
});

test("handles uppercase filenames and media types", () => {
  assert.equal(
    getDocumentPreviewKind("HOMEWORK.PDF", "Application/PDF"),
    "pdf",
  );
});

test("recognizes plain-text documents with charset parameters", () => {
  assert.equal(
    getDocumentPreviewKind("notes.txt", "text/plain; charset=utf-8"),
    "text",
  );
});

test("recognizes supported CSV media types", () => {
  for (const mediaType of ["text/csv", "text/plain", "application/csv"]) {
    assert.equal(getDocumentPreviewKind("grades.csv", mediaType), "text");
  }
});

test("recognizes supported image formats", () => {
  const formats = [
    ["diagram.png", "image/png"],
    ["diagram.jpg", "image/jpeg"],
    ["diagram.jpeg", "image/jpeg"],
    ["diagram.webp", "image/webp"],
    ["diagram.gif", "image/gif"],
    ["diagram.svg", "image/svg+xml"],
  ];

  for (const [filename, mediaType] of formats) {
    assert.equal(getDocumentPreviewKind(filename, mediaType), "image");
  }
});

test("rejects HTML responses disguised as supported documents", () => {
  for (const filename of [
    "document.pdf",
    "notes.txt",
    "grades.csv",
    "image.svg",
  ]) {
    assert.equal(getDocumentPreviewKind(filename, "text/html"), null);
  }
});

test("rejects mismatched document extensions and media types", () => {
  assert.equal(getDocumentPreviewKind("notes.pdf", "text/plain"), null);

  assert.equal(getDocumentPreviewKind("notes.txt", "application/pdf"), null);

  assert.equal(getDocumentPreviewKind("image.png", "image/jpeg"), null);
});

test("rejects unsupported office-document previews", () => {
  assert.equal(
    getDocumentPreviewKind(
      "assignment.docx",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    null,
  );

  assert.equal(
    getDocumentPreviewKind(
      "slides.pptx",
      "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    null,
  );
});

test("rejects missing and generic media types", () => {
  assert.equal(getDocumentPreviewKind("homework.pdf", ""), null);

  assert.equal(
    getDocumentPreviewKind("homework.pdf", "application/octet-stream"),
    null,
  );
});

test("rejects unsupported filename extensions", () => {
  assert.equal(getDocumentPreviewKind("document.html", "text/html"), null);

  assert.equal(getDocumentPreviewKind("document", "application/pdf"), null);

  assert.equal(
    getDocumentPreviewKind("document.pdf.exe", "application/pdf"),
    null,
  );
});
