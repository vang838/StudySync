import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_SELECTED_DOCUMENTS,
  documentScopePayload,
  parseDocumentOptions,
  parseDocumentScope,
  sameDocumentScope,
  toggleDocumentSelection,
  unavailableSelectedDocuments,
} from "../components/assistant/document-context.mts";

function option(documentId, status = "ready", overrides = {}) {
  return {
    document_id: documentId,
    version_id: `${documentId}-v1`,
    course_id: "CS101",
    title: documentId,
    original_filename: `${documentId}.txt`,
    status,
    ...overrides,
  };
}

test("accepts and sorts valid document options", () => {
  const options = parseDocumentOptions(
    [option("notes"), option("assignment"), option("lecture")],
    "CS101",
  );

  assert.deepEqual(
    options.map((item) => item.document_id),
    ["assignment", "lecture", "notes"],
  );
});

test("recognizes every supported readiness status", () => {
  const statuses = ["queued", "processing", "ready", "failed", "unavailable"];

  const options = parseDocumentOptions(
    statuses.map((status) => option(status, status)),
    "CS101",
  );

  assert.deepEqual(
    new Set(options.map((item) => item.status)),
    new Set(statuses),
  );
});

test("rejects documents belonging to another course", () => {
  assert.throws(
    () =>
      parseDocumentOptions(
        [option("other", "ready", { course_id: "CS202" })],
        "CS101",
      ),
    /Invalid document option/,
  );
});

test("rejects malformed and duplicate document options", () => {
  const invalidOptions = [
    null,
    {},
    [null],
    [option("notes", "unknown")],
    [option("")],
    [option("notes", "ready", { title: null })],
    [option("notes", "ready", { version_id: null })],
    [option("notes"), option("notes")],
  ];

  for (const value of invalidOptions) {
    assert.throws(() => parseDocumentOptions(value, "CS101"));
  }
});

test("selects ready documents without modifying the original selection", () => {
  const selected = ["notes"];

  const result = toggleDocumentSelection(selected, option("assignment"), false);

  assert.deepEqual(result, ["assignment", "notes"]);
  assert.deepEqual(selected, ["notes"]);
});

test("allows an existing selection to be removed", () => {
  assert.deepEqual(
    toggleDocumentSelection(["notes"], option("notes"), false),
    [],
  );

  assert.deepEqual(
    toggleDocumentSelection(["notes"], option("notes", "failed"), false),
    [],
  );
});

test("prevents selecting unready documents", () => {
  for (const status of ["queued", "processing", "failed", "unavailable"]) {
    assert.deepEqual(
      toggleDocumentSelection([], option("notes", status), false),
      [],
    );
  }
});

test("enforces the maximum selection count", () => {
  const selected = Array.from(
    { length: MAX_SELECTED_DOCUMENTS },
    (_, index) => `document-${index}`,
  );

  assert.deepEqual(
    toggleDocumentSelection(selected, option("another"), false),
    selected,
  );

  assert.equal(
    toggleDocumentSelection(selected, option(selected[0]), false).length,
    MAX_SELECTED_DOCUMENTS - 1,
  );
});

test("prevents changes to locked conversation selections", () => {
  const selected = ["notes"];

  assert.deepEqual(
    toggleDocumentSelection(selected, option("another"), true),
    selected,
  );

  assert.deepEqual(
    toggleDocumentSelection(selected, option("notes"), true),
    selected,
  );
});

test("restores and normalizes persisted document scope", () => {
  assert.deepEqual(parseDocumentScope(null), []);

  assert.deepEqual(parseDocumentScope(["notes", "assignment", "notes"]), [
    "assignment",
    "notes",
  ]);
});

test("rejects missing or malformed persisted document scope", () => {
  const invalidScopes = [
    undefined,
    [],
    {},
    "notes",
    [null],
    [""],
    [" "],
    [" notes "],
    ["x".repeat(33)],
    Array.from({ length: 21 }, (_, index) => `doc-${index}`),
  ];

  for (const scope of invalidScopes) {
    assert.throws(
      () => parseDocumentScope(scope),
      /Invalid conversation document scope/,
    );
  }
});

test("validates response scope independently of document ordering", () => {
  assert.equal(
    sameDocumentScope(["notes", "assignment"], ["assignment", "notes"]),
    true,
  );

  assert.equal(sameDocumentScope(["notes"], ["another"]), false);

  assert.equal(sameDocumentScope(["notes"], null), false);
  assert.equal(sameDocumentScope([], null), true);
  assert.throws(() => sameDocumentScope(["notes"], undefined));
});

test("serializes explicit selections without sending an empty document array", () => {
  assert.deepEqual(documentScopePayload([]), {});

  assert.deepEqual(documentScopePayload(["notes", "assignment"]), {
    document_ids: ["assignment", "notes"],
  });
});

test("identifies revoked and unready selections without changing the scope", () => {
  const selected = ["mine", "pending", "removed"];

  const unavailable = unavailableSelectedDocuments(selected, [
    option("mine"),
    option("pending", "processing"),
  ]);

  assert.deepEqual(unavailable, ["pending", "removed"]);
  assert.deepEqual(selected, ["mine", "pending", "removed"]);
});
