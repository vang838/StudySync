import assert from "node:assert/strict";
import test from "node:test";

import {
  citationDocumentKey,
  getCitationDocumentRequest,
  getCitationDocumentRequests,
  parseCitationDocumentMetadata,
} from "../components/assistant/citation-documents.mts";

import {
  getDocumentVersionUrl,
  getDocumentContentUrl,
  getPdfPreviewUrl,
} from "../components/documents/document-preview.mts";

function citation(overrides = {}) {
  return {
    source_type: "internal",
    evidence_id: "evidence-1",
    claim_ids: ["claim-1"],
    document_id: "document-1",
    version_id: "version-1",
    chunk_id: "chunk-1",
    page_start: 1,
    page_end: 1,
    section_title: null,
    ...overrides,
  };
}

function metadata(overrides = {}) {
  return {
    document_id: "document-1",
    version_id: "version-1",
    version_number: 1,
    course_id: "CS101",
    title: "Homework 3",
    original_filename: "HW3.pdf",
    media_type: "application/pdf",
    ...overrides,
  };
}

const request = {
  documentId: "document-1",
  versionId: "version-1",
};

test("consolidates metadata requests for different pages of the same version", () => {
  const sources = [
    { number: 1, citation: citation() },
    {
      number: 2,
      citation: citation({ page_start: 2, page_end: 3 }),
    },
  ];

  assert.deepEqual(getCitationDocumentRequests(sources), [request]);
});

test("preserves separate metadata requests for distinct document versions", () => {
  const sources = [
    { number: 1, citation: citation() },
    {
      number: 2,
      citation: citation({ version_id: "version-2" }),
    },
  ];

  assert.deepEqual(getCitationDocumentRequests(sources), [
    request,
    { documentId: "document-1", versionId: "version-2" },
  ]);

  assert.notEqual(
    citationDocumentKey(request),
    citationDocumentKey({
      documentId: "document-1",
      versionId: "version-2",
    }),
  );
});

test("ignores external sources and legacy citations without version IDs", () => {
  const sources = [
    {
      number: 1,
      citation: {
        source_type: "external",
        evidence_id: "external-1",
        claim_ids: ["claim-1"],
        provider: "searxng",
        title: "External reference",
        url: "https://example.edu/reference",
      },
    },
    {
      number: 2,
      citation: citation({ version_id: undefined }),
    },
    {
      number: 3,
      citation: citation({ version_id: null }),
    },
  ];

  assert.deepEqual(getCitationDocumentRequests(sources), []);
});

test("rejects invalid document and version identifiers", () => {
  for (const value of ["", "..", "../document", "a/b", "x".repeat(33)]) {
    assert.equal(
      getCitationDocumentRequest(citation({ document_id: value })),
      null,
    );

    assert.equal(
      getCitationDocumentRequest(citation({ version_id: value })),
      null,
    );
  }
});

test("accepts metadata for the exact requested document version", () => {
  assert.deepEqual(
    parseCitationDocumentMetadata(metadata(), request),
    metadata(),
  );
});

test("rejects metadata belonging to another document or version", () => {
  assert.throws(() =>
    parseCitationDocumentMetadata(
      metadata({ document_id: "document-2" }),
      request,
    ),
  );

  assert.throws(() =>
    parseCitationDocumentMetadata(
      metadata({ version_id: "version-2" }),
      request,
    ),
  );
});

test("rejects malformed document metadata", () => {
  const invalidValues = [
    null,
    [],
    {},
    metadata({ version_number: 0 }),
    metadata({ version_number: 1.5 }),
    metadata({ version_number: "1" }),
    metadata({ title: null }),
    metadata({ original_filename: null }),
    metadata({ course_id: null }),
    metadata({ media_type: null }),
  ];

  for (const value of invalidValues) {
    assert.throws(
      () => parseCitationDocumentMetadata(value, request),
      /Invalid document metadata response/,
    );
  }
});

test("preserves existing latest-version preview and download URLs", () => {
  assert.equal(
    getDocumentContentUrl("document-1"),
    "/api/documents/document-1",
  );

  assert.equal(
    getDocumentContentUrl("document-1", undefined, true),
    "/api/documents/document-1?preview=true",
  );
});

test("uses the cited version for both preview and download", () => {
  const versionUrl = getDocumentVersionUrl("document-1", "version-1");

  assert.equal(versionUrl, "/api/documents/document-1/versions/version-1");

  assert.equal(
    getDocumentContentUrl("document-1", "version-1"),
    `${versionUrl}?download=true`,
  );

  assert.equal(
    getDocumentContentUrl("document-1", "version-1", true),
    `${versionUrl}?download=true`,
  );
});

test("adds only valid positive integer PDF page fragments", () => {
  const url = "blob:example-document";

  assert.equal(getPdfPreviewUrl(url, 1), `${url}#page=1`);
  assert.equal(getPdfPreviewUrl(url, 3), `${url}#page=3`);

  for (const page of [undefined, null, 0, -1, 1.5, NaN, Infinity, "3"]) {
    assert.equal(getPdfPreviewUrl(url, page), url);
  }
});
