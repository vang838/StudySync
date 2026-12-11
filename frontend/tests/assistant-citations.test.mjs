import assert from "node:assert/strict";
import test from "node:test";

import {
  buildCitationIndex,
  citationRelationshipLabel,
  formatCitationLocation,
  getSafeCitationUrl,
  getVisibleClaims,
} from "../components/assistant/assistant-citations.mts";

function association(evidenceId, relationship = "supports", confidence = 0.95) {
  return {
    evidence_id: evidenceId,
    relationship,
    confidence,
  };
}

function claim(claimId, evidence, overrides = {}) {
  return {
    claim_id: claimId,
    text: `Text for ${claimId}`,
    evidence,
    has_agreement: false,
    has_conflict: false,
    is_insufficient: false,
    ...overrides,
  };
}

function internal(evidenceId, claimIds, overrides = {}) {
  return {
    source_type: "internal",
    evidence_id: evidenceId,
    claim_ids: claimIds,
    document_id: "document-1",
    version_id: "version-1",
    chunk_id: evidenceId,
    page_start: 1,
    page_end: 1,
    section_title: null,
    ...overrides,
  };
}

function external(evidenceId, claimIds, overrides = {}) {
  return {
    source_type: "external",
    evidence_id: evidenceId,
    claim_ids: claimIds,
    provider: "searxng",
    title: "Reference article",
    url: "https://example.edu/reference",
    ...overrides,
  };
}

test("numbers sources according to first claim appearance", () => {
  const claims = [
    claim("claim-1", [association("evidence-2")]),
    claim("claim-2", [association("evidence-1")]),
  ];

  const citations = [
    internal("evidence-1", ["claim-2"], {
      page_start: 2,
      page_end: 2,
    }),
    internal("evidence-2", ["claim-1"]),
  ];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 2);
  assert.equal(result.sources[0].citation.evidence_id, "evidence-2");
  assert.equal(result.sources[1].citation.evidence_id, "evidence-1");

  assert.equal(result.referencesByClaim.get("claim-1")[0].number, 1);

  assert.equal(result.referencesByClaim.get("claim-2")[0].number, 2);
});

test("reuses the same source number across multiple claims", () => {
  const claims = [
    claim("claim-1", [association("evidence-1")]),
    claim("claim-2", [association("evidence-1")]),
  ];

  const citations = [internal("evidence-1", ["claim-1", "claim-2"])];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 1);

  for (const item of claims) {
    assert.deepEqual(result.referencesByClaim.get(item.claim_id), [
      { number: 1, relationships: ["supports"] },
    ]);
  }
});

test("consolidates chunks from the same document version and location", () => {
  const claims = [
    claim("claim-1", [association("evidence-1"), association("evidence-2")]),
  ];

  const citations = [
    internal("evidence-1", ["claim-1"]),
    internal("evidence-2", ["claim-1"], { page_end: null }),
  ];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 1);
  assert.deepEqual(result.referencesByClaim.get("claim-1"), [
    { number: 1, relationships: ["supports"] },
  ]);
});

test("preserves distinct and overlapping page ranges", () => {
  const claims = [
    claim("claim-1", [
      association("evidence-1"),
      association("evidence-2"),
      association("evidence-3"),
    ]),
  ];

  const citations = [
    internal("evidence-1", ["claim-1"]),
    internal("evidence-2", ["claim-1"], {
      page_start: 1,
      page_end: 2,
    }),
    internal("evidence-3", ["claim-1"], {
      page_start: 2,
      page_end: 2,
    }),
  ];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 3);
  assert.deepEqual(
    result.referencesByClaim.get("claim-1").map((item) => item.number),
    [1, 2, 3],
  );
});

test("does not merge distinct documents, versions, or sections", () => {
  const claims = [
    claim("claim-1", [
      association("evidence-1"),
      association("evidence-2"),
      association("evidence-3"),
      association("evidence-4"),
    ]),
  ];

  const citations = [
    internal("evidence-1", ["claim-1"]),
    internal("evidence-2", ["claim-1"], {
      document_id: "document-2",
    }),
    internal("evidence-3", ["claim-1"], {
      version_id: "version-2",
    }),
    internal("evidence-4", ["claim-1"], {
      section_title: "Different section",
    }),
  ];

  assert.equal(buildCitationIndex(claims, citations).sources.length, 4);
});

test("does not assume legacy citations have the same document version", () => {
  const claims = [
    claim("claim-1", [association("evidence-1"), association("evidence-2")]),
  ];

  const citations = [
    internal("evidence-1", ["claim-1"], {
      version_id: null,
    }),
    internal("evidence-2", ["claim-1"], {
      version_id: null,
    }),
  ];

  assert.equal(buildCitationIndex(claims, citations).sources.length, 2);
});

test("deduplicates external citations with the same URL", () => {
  const claims = [
    claim("claim-1", [association("evidence-1")]),
    claim("claim-2", [association("evidence-2")]),
  ];

  const citations = [
    external("evidence-1", ["claim-1"]),
    external("evidence-2", ["claim-2"], {
      provider: "another-provider",
    }),
  ];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 1);
  assert.equal(result.referencesByClaim.get("claim-2")[0].number, 1);
});

test("excludes irrelevant, low-confidence, and unassociated evidence", () => {
  const claims = [
    claim("claim-1", [
      association("irrelevant", "irrelevant"),
      association("low-confidence", "supports", 0.2),
      association("missing-claim"),
      association("valid"),
    ]),
  ];

  const citations = [
    internal("irrelevant", ["claim-1"]),
    internal("low-confidence", ["claim-1"]),
    internal("missing-claim", ["claim-2"]),
    internal("unassociated", ["claim-1"]),
    internal(null, ["claim-1"]),
    internal("valid", ["claim-1"]),
  ];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 1);
  assert.equal(result.sources[0].citation.evidence_id, "valid");
});

test("retains supporting and contradictory relationships for a shared source", () => {
  const claims = [
    claim("claim-1", [
      association("supporting"),
      association("contradicting", "contradicts"),
    ]),
  ];

  const citations = [
    internal("supporting", ["claim-1"]),
    internal("contradicting", ["claim-1"]),
  ];

  const result = buildCitationIndex(claims, citations);
  const reference = result.referencesByClaim.get("claim-1")[0];

  assert.equal(result.sources.length, 1);
  assert.deepEqual(reference.relationships, ["contradicts", "supports"]);

  assert.equal(
    citationRelationshipLabel(reference.relationships),
    "Supports and conflicts",
  );
});

test("preserves different relationships to the same source across claims", () => {
  const claims = [
    claim("claim-1", [association("evidence-1")]),
    claim("claim-2", [association("evidence-1", "contradicts")]),
  ];

  const citations = [internal("evidence-1", ["claim-1", "claim-2"])];

  const result = buildCitationIndex(claims, citations);

  assert.equal(result.sources.length, 1);

  assert.deepEqual(result.referencesByClaim.get("claim-1"), [
    { number: 1, relationships: ["supports"] },
  ]);

  assert.deepEqual(result.referencesByClaim.get("claim-2"), [
    { number: 1, relationships: ["contradicts"] },
  ]);

  assert.equal(citationRelationshipLabel(["supports"]), "Supports");
  assert.equal(citationRelationshipLabel(["contradicts"]), "Conflicts");
});

test("does not display unresolved claims as a sufficient answer", () => {
  const claims = [claim("claim-1", [], { is_insufficient: true })];

  assert.deepEqual(getVisibleClaims(claims, "insufficient"), []);
  assert.deepEqual(getVisibleClaims(claims, "sufficient"), []);
  assert.deepEqual(getVisibleClaims(claims), []);
});

test("preserves unresolved claims when evidence conflicts", () => {
  const claims = [
    claim("claim-1", [], {
      has_conflict: true,
      is_insufficient: true,
    }),
  ];

  assert.deepEqual(getVisibleClaims(claims, "conflicting"), claims);
});

test("does not generate sources for responses without visible claims", () => {
  const result = buildCitationIndex([], [internal("evidence-1", ["claim-1"])]);

  assert.deepEqual(result.sources, []);
  assert.equal(result.referencesByClaim.size, 0);
});

test("formats citation page ranges and section names", () => {
  assert.equal(
    formatCitationLocation(internal("evidence-1", ["claim-1"])),
    "Page 1",
  );

  assert.equal(
    formatCitationLocation(
      internal("evidence-1", ["claim-1"], {
        page_start: 2,
        page_end: 4,
        section_title: "Encryption",
      }),
    ),
    "Encryption · Pages 2–4",
  );

  assert.equal(
    formatCitationLocation(
      internal("evidence-1", ["claim-1"], {
        page_start: null,
        page_end: null,
      }),
    ),
    null,
  );
});

test("allows safe HTTP links and rejects unsafe citation URLs", () => {
  assert.equal(
    getSafeCitationUrl("https://example.edu/reference"),
    "https://example.edu/reference",
  );

  assert.equal(
    getSafeCitationUrl("http://example.edu/reference"),
    "http://example.edu/reference",
  );

  for (const url of [
    "javascript:alert(1)",
    "data:text/html,example",
    "file:///etc/passwd",
    "https://user:password@example.edu",
    "/relative/path",
    "//example.edu/reference",
    "not a URL",
  ]) {
    assert.equal(getSafeCitationUrl(url), null);
  }
});
