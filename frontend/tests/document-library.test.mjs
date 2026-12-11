import assert from "node:assert/strict";
import test from "node:test";

import {
  filterDocuments,
  formatFileSize,
  getLatestDocuments,
  getPublicationLabel,
  supportsDocumentPreview,
} from "../app/dashboard/documents/document-library.ts";

function createDocument(overrides = {}) {
  return {
    document_id: "document-1",
    version_id: "version-1",
    course_id: "COMPSCI 535",
    title: "Algorithm Design",
    original_filename: "algorithms.pdf",
    file_size_bytes: 2048,
    created_at: "2026-12-01T12:00:00Z",
    is_published: false,
    is_published_by_current_user: false,
    ...overrides,
  };
}

test("keeps only the latest version of each document", () => {
  const older = createDocument();
  const newer = createDocument({
    version_id: "version-2",
    created_at: "2026-12-02T12:00:00Z",
  });

  const result = getLatestDocuments([older, newer]);

  assert.equal(result.length, 1);
  assert.equal(result[0].version_id, "version-2");
});

test("sorts documents newest first without changing the input", () => {
  const older = createDocument();
  const newer = createDocument({
    document_id: "document-2",
    created_at: "2026-12-03T12:00:00Z",
  });

  const documents = [older, newer];
  const result = getLatestDocuments(documents);

  assert.deepEqual(result, [newer, older]);
  assert.deepEqual(documents, [older, newer]);
});

test("searches titles without case sensitivity", () => {
  const document = createDocument();

  assert.deepEqual(filterDocuments([document], "  ALGORITHM  ", ""), [
    document,
  ]);
});

test("searches original filenames and course identifiers", () => {
  const document = createDocument();

  assert.deepEqual(filterDocuments([document], "algorithms.pdf", ""), [
    document,
  ]);

  assert.deepEqual(filterDocuments([document], "compsci 535", ""), [document]);
});

test("combines search and course filters", () => {
  const first = createDocument();
  const second = createDocument({
    document_id: "document-2",
    course_id: "COMPSCI 537",
  });

  assert.deepEqual(
    filterDocuments([first, second], "algorithm", "COMPSCI 535"),
    [first],
  );
});

test("returns no documents when filters do not match", () => {
  assert.deepEqual(filterDocuments([createDocument()], "calculus", ""), []);
});

test("identifies private documents", () => {
  assert.equal(getPublicationLabel(createDocument()), "Private");
});

test("identifies documents published by the current user", () => {
  const document = createDocument({
    is_published: true,
    is_published_by_current_user: true,
  });

  assert.equal(getPublicationLabel(document), "Published by you");
});

test("distinguishes publication by other users", () => {
  const document = createDocument({
    is_published: true,
    is_published_by_current_user: false,
  });

  assert.equal(getPublicationLabel(document), "Published to course");
});

test("formats document file sizes", () => {
  assert.equal(formatFileSize(512), "512 B");
  assert.equal(formatFileSize(2048), "2.0 KB");
  assert.equal(formatFileSize(1048576), "1.0 MB");
});

test("supports browser previews for PDF and text documents", () => {
  assert.equal(supportsDocumentPreview("lecture.pdf"), true);
  assert.equal(supportsDocumentPreview("notes.TXT"), true);
  assert.equal(supportsDocumentPreview("slides.pptx"), false);
  assert.equal(supportsDocumentPreview("assignment.docx"), false);
});
