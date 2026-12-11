export type InternalCitation = {
  source_type: "internal";
  evidence_id: string | null;
  claim_ids: string[];
  document_id: string;
  version_id?: string | null;
  chunk_id?: string | null;
  page_start: number | null;
  page_end: number | null;
  section_title: string | null;
};

export type ExternalCitation = {
  source_type: "external";
  evidence_id: string | null;
  claim_ids: string[];
  provider: string;
  title: string | null;
  url: string;
};

export type Citation = InternalCitation | ExternalCitation;

export type ClaimEvidenceAssociation = {
  evidence_id: string;
  relationship: "supports" | "contradicts" | "irrelevant";
  confidence: number;
};

export type GeneratedClaim = {
  claim_id: string;
  text: string;
  evidence: ClaimEvidenceAssociation[];
  has_agreement: boolean;
  has_conflict: boolean;
  is_insufficient: boolean;
};

export type EvidenceStatus =
  | "not_applicable"
  | "sufficient"
  | "conflicting"
  | "insufficient";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: "general" | "course";
  evidenceStatus?: EvidenceStatus;
  citations?: Citation[];
  claims?: GeneratedClaim[];
};

export type CitationRelationship = "supports" | "contradicts";

export type CitationSource = {
  number: number;
  citation: Citation;
};

export type ClaimCitationReference = {
  number: number;
  relationships: CitationRelationship[];
};

export type CitationIndex = {
  sources: CitationSource[];
  referencesByClaim: Map<string, ClaimCitationReference[]>;
};

function citationIdentity(citation: Citation): string {
  if (citation.source_type === "external") {
    return JSON.stringify(["external", citation.url]);
  }

  return JSON.stringify([
    "internal",
    citation.document_id,
    citation.version_id ?? null,
    citation.version_id ? null : (citation.chunk_id ?? citation.evidence_id),
    citation.page_start,
    citation.page_end ?? citation.page_start,
    citation.section_title ?? null,
  ]);
}

export function getVisibleClaims(
  claims: GeneratedClaim[],
  status?: EvidenceStatus,
): GeneratedClaim[] {
  if (status === "insufficient") return [];

  const hasUnresolvedClaim = claims.some((claim) => claim.is_insufficient);

  if (hasUnresolvedClaim && status !== "conflicting") {
    return [];
  }

  return claims;
}

export function buildCitationIndex(
  claims: GeneratedClaim[],
  citations: Citation[],
): CitationIndex {
  const sources: CitationSource[] = [];
  const sourcesByIdentity = new Map<string, CitationSource>();

  const referencesByClaim = new Map<string, ClaimCitationReference[]>();

  for (const claim of claims) {
    const relationshipsBySource = new Map<number, Set<CitationRelationship>>();

    for (const citation of citations) {
      if (
        !citation.evidence_id ||
        !citation.claim_ids.includes(claim.claim_id)
      ) {
        continue;
      }

      const relationships = claim.evidence.flatMap(
        (association): CitationRelationship[] =>
          association.evidence_id === citation.evidence_id &&
          association.confidence >= 0.5 &&
          association.relationship !== "irrelevant"
            ? [association.relationship]
            : [],
      );

      if (relationships.length === 0) continue;

      const identity = citationIdentity(citation);

      let source = sourcesByIdentity.get(identity);

      if (!source) {
        source = {
          number: sources.length + 1,
          citation,
        };

        sources.push(source);
        sourcesByIdentity.set(identity, source);
      }

      let sourceRelationships = relationshipsBySource.get(source.number);

      if (!sourceRelationships) {
        sourceRelationships = new Set<CitationRelationship>();
        relationshipsBySource.set(source.number, sourceRelationships);
      }

      for (const relationship of relationships) {
        sourceRelationships.add(relationship);
      }
    }

    referencesByClaim.set(
      claim.claim_id,
      [...relationshipsBySource.entries()]
        .sort(([first], [second]) => first - second)
        .map(([number, relationships]) => ({
          number,
          relationships: [...relationships].sort(),
        })),
    );
  }

  return { sources, referencesByClaim };
}

export function formatCitationLocation(
  citation: InternalCitation,
): string | null {
  const page =
    citation.page_start !== null
      ? citation.page_end !== null && citation.page_end !== citation.page_start
        ? `Pages ${citation.page_start}–${citation.page_end}`
        : `Page ${citation.page_start}`
      : null;

  return [citation.section_title, page].filter(Boolean).join(" · ") || null;
}

export function citationRelationshipLabel(
  relationships: CitationRelationship[],
): string {
  if (
    relationships.includes("supports") &&
    relationships.includes("contradicts")
  ) {
    return "Supports and conflicts";
  }

  return relationships.includes("contradicts") ? "Conflicts" : "Supports";
}

export function getSafeCitationUrl(url: string): string | null {
  try {
    const parsed = new URL(url);

    if (
      !["http:", "https:"].includes(parsed.protocol) ||
      parsed.username ||
      parsed.password
    ) {
      return null;
    }

    return parsed.href;
  } catch {
    return null;
  }
}
