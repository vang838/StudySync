import type {
  CitationSource,
  InternalCitation,
} from "./assistant-citations.mts";

export type CitationDocumentRequest = {
  documentId: string;
  versionId: string;
};

export type CitationDocumentMetadata = {
  document_id: string;
  version_id: string;
  version_number: number;
  course_id: string;
  title: string;
  original_filename: string;
  media_type: string;
};

const DOCUMENT_ID_PATTERN = /^[A-Za-z0-9_-]{1,32}$/;

export function getCitationDocumentRequest(
  citation: InternalCitation,
): CitationDocumentRequest | null {
  if (
    !DOCUMENT_ID_PATTERN.test(citation.document_id) ||
    typeof citation.version_id !== "string" ||
    !DOCUMENT_ID_PATTERN.test(citation.version_id)
  ) {
    return null;
  }

  return {
    documentId: citation.document_id,
    versionId: citation.version_id,
  };
}

export function citationDocumentKey(request: CitationDocumentRequest): string {
  return JSON.stringify([request.documentId, request.versionId]);
}

export function getCitationDocumentRequests(
  sources: CitationSource[],
): CitationDocumentRequest[] {
  const requests = new Map<string, CitationDocumentRequest>();

  for (const { citation } of sources) {
    if (citation.source_type !== "internal") continue;

    const request = getCitationDocumentRequest(citation);

    if (request) {
      requests.set(citationDocumentKey(request), request);
    }
  }

  return [...requests.values()].sort((first, second) =>
    citationDocumentKey(first).localeCompare(citationDocumentKey(second)),
  );
}

export function parseCitationDocumentMetadata(
  value: unknown,
  request: CitationDocumentRequest,
): CitationDocumentMetadata {
  if (!value || typeof value !== "object") {
    throw new Error("Invalid document metadata response.");
  }

  const item = value as Record<string, unknown>;

  if (
    item.document_id !== request.documentId ||
    item.version_id !== request.versionId ||
    typeof item.version_number !== "number" ||
    !Number.isSafeInteger(item.version_number) ||
    item.version_number < 1 ||
    typeof item.course_id !== "string" ||
    typeof item.title !== "string" ||
    typeof item.original_filename !== "string" ||
    typeof item.media_type !== "string"
  ) {
    throw new Error("Invalid document metadata response.");
  }

  return {
    document_id: request.documentId,
    version_id: request.versionId,
    version_number: item.version_number,
    course_id: item.course_id,
    title: item.title,
    original_filename: item.original_filename,
    media_type: item.media_type,
  };
}
