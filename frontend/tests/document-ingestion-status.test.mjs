import assert from "node:assert/strict";
import test from "node:test";

import {
  getIngestionPresentation,
  isIngestionPending,
  parseIngestionStatus,
} from "../app/dashboard/documents/document-ingestion.ts";

function createIngestion(overrides = {}) {
  return {
    document_id: "document-1",
    job_id: "job-1",
    status: "queued",
    current_stage: "uploaded",
    retry_count: 0,
    failure_code: null,
    completed_at: null,
    ...overrides,
  };
}

test("accepts a valid ingestion status response", () => {
  const ingestion = createIngestion();

  assert.deepEqual(parseIngestionStatus(ingestion, "document-1"), ingestion);
});

test("rejects status belonging to another document", () => {
  assert.equal(parseIngestionStatus(createIngestion(), "document-2"), null);
});

test("rejects unsupported ingestion states", () => {
  assert.equal(
    parseIngestionStatus(createIngestion({ status: "unknown" }), "document-1"),
    null,
  );
});

test("rejects malformed ingestion responses", () => {
  for (const value of [null, undefined, [], {}, "ready", 42]) {
    assert.equal(parseIngestionStatus(value, "document-1"), null);
  }
});

test("rejects invalid retry counts", () => {
  for (const retryCount of [-1, 1.5, "2", null]) {
    assert.equal(
      parseIngestionStatus(
        createIngestion({ retry_count: retryCount }),
        "document-1",
      ),
      null,
    );
  }
});

test("polls queued and processing ingestion jobs", () => {
  assert.equal(isIngestionPending(createIngestion({ status: "queued" })), true);

  assert.equal(
    isIngestionPending(createIngestion({ status: "processing" })),
    true,
  );
});

test("does not poll terminal ingestion states", () => {
  assert.equal(isIngestionPending(createIngestion({ status: "ready" })), false);

  assert.equal(
    isIngestionPending(createIngestion({ status: "failed" })),
    false,
  );
});

test("does not poll missing or unavailable status responses", () => {
  assert.equal(isIngestionPending(null), false);
  assert.equal(isIngestionPending(undefined), false);
});

test("distinguishes loading from unavailable status", () => {
  assert.equal(getIngestionPresentation(undefined).label, "Checking status");

  assert.equal(getIngestionPresentation(null).label, "Status unavailable");
});

test("presents queued jobs without claiming retrieval readiness", () => {
  const presentation = getIngestionPresentation(createIngestion());

  assert.equal(presentation.label, "Queued");
  assert.equal(presentation.tone, "neutral");
});

test("identifies jobs waiting for another attempt", () => {
  const presentation = getIngestionPresentation(
    createIngestion({ retry_count: 1 }),
  );

  assert.equal(presentation.label, "Queued");
  assert.match(presentation.description, /another processing attempt/);
});

test("presents initial processing and chunked stages", () => {
  const initial = getIngestionPresentation(
    createIngestion({
      status: "processing",
      current_stage: "uploaded",
    }),
  );

  const chunked = getIngestionPresentation(
    createIngestion({
      status: "processing",
      current_stage: "chunked",
    }),
  );

  assert.equal(initial.label, "Processing");
  assert.equal(initial.tone, "processing");
  assert.match(initial.description, /Extracting/);
  assert.match(chunked.description, /embeddings and vector indexing/);
});

test("identifies successfully indexed documents", () => {
  const presentation = getIngestionPresentation(
    createIngestion({
      status: "ready",
      current_stage: "indexed",
      completed_at: "2026-12-11T18:00:00Z",
    }),
  );

  assert.equal(presentation.label, "Ready");
  assert.equal(presentation.tone, "success");
  assert.match(presentation.description, /available for AI retrieval/);
});

test("presents failed jobs without exposing internal failure details", () => {
  const presentation = getIngestionPresentation(
    createIngestion({
      status: "failed",
      retry_count: 3,
      failure_code: "InternalProviderException",
    }),
  );

  assert.equal(presentation.label, "Failed");
  assert.equal(presentation.tone, "error");
  assert.doesNotMatch(presentation.description, /InternalProviderException/);
});
