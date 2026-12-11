"use client";

import { useEffect, useId, useState } from "react";

import AssistantMarkdown from "./AssistantMarkdown";
import DocumentPreviewDialog from "@/components/documents/DocumentPreviewDialog";

import {
  getDocumentContentUrl,
  getDocumentPreviewKind,
  getDocumentVersionUrl,
} from "@/components/documents/document-preview.mts";

import {
  buildCitationIndex,
  citationRelationshipLabel,
  formatCitationLocation,
  getSafeCitationUrl,
  getVisibleClaims,
  type ChatMessage,
  type CitationSource,
  type ClaimCitationReference,
  type InternalCitation,
} from "./assistant-citations.mts";

import {
  citationDocumentKey,
  getCitationDocumentRequest,
  getCitationDocumentRequests,
  parseCitationDocumentMetadata,
  type CitationDocumentMetadata,
  type CitationDocumentRequest,
} from "./citation-documents.mts";

type CitationMarkersProps = {
  references: ClaimCitationReference[];
  sourcePrefix: string;
};

type DocumentMetadataResult = {
  requestKey: string;
  documents: Map<string, CitationDocumentMetadata | null>;
};

function useCitationDocuments(sources: CitationSource[]) {
  const requestKey = JSON.stringify(getCitationDocumentRequests(sources));

  const [result, setResult] = useState<DocumentMetadataResult | null>(null);

  useEffect(() => {
    const requests: CitationDocumentRequest[] = JSON.parse(requestKey);

    if (requests.length === 0) return;

    const controller = new AbortController();

    async function loadDocuments() {
      const entries = await Promise.all(
        requests.map(async (request) => {
          const key = citationDocumentKey(request);

          try {
            const response = await fetch(
              getDocumentVersionUrl(request.documentId, request.versionId),
              {
                cache: "no-store",
                signal: controller.signal,
              },
            );

            if (!response.ok) {
              throw new Error("Document metadata is unavailable.");
            }

            const metadata = parseCitationDocumentMetadata(
              await response.json(),
              request,
            );

            return [key, metadata] as const;
          } catch {
            return [key, null] as const;
          }
        }),
      );

      if (!controller.signal.aborted) {
        setResult({
          requestKey,
          documents: new Map(entries),
        });
      }
    }

    void loadDocuments();

    return () => controller.abort();
  }, [requestKey]);

  return result?.requestKey === requestKey ? result.documents : undefined;
}

function CitationMarkers({ references, sourcePrefix }: CitationMarkersProps) {
  function navigateToSource(number: number) {
    const source = document.getElementById(`${sourcePrefix}-${number}`);

    if (!source) return;

    source.focus({ preventScroll: true });
    source.scrollIntoView({ block: "nearest" });
  }

  return (
    <>
      {references.map((reference) => {
        const relationship = citationRelationshipLabel(reference.relationships);

        const conflicts = reference.relationships.includes("contradicts");

        return (
          <button
            key={reference.number}
            type="button"
            aria-label={`${relationship}: go to source ${reference.number}`}
            title={`${relationship}: source ${reference.number}`}
            onClick={() => navigateToSource(reference.number)}
            className={`ml-1 inline-flex min-h-6 items-center rounded-sm px-1 text-xs font-medium align-baseline hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
              conflicts
                ? "bg-amber-500/10 text-amber-700 dark:text-amber-400"
                : "bg-primary/10 text-primary"
            }`}
          >
            {conflicts ? `${relationship} ` : ""}[{reference.number}]
          </button>
        );
      })}
    </>
  );
}

function InternalDocumentSource({
  citation,
  metadata,
}: {
  citation: InternalCitation;
  metadata: CitationDocumentMetadata | null | undefined;
}) {
  const location = formatCitationLocation(citation);
  const request = getCitationDocumentRequest(citation);

  if (!metadata) {
    return (
      <>
        <p
          title={`Document ${citation.document_id}`}
          className="break-words font-medium"
        >
          Document {citation.document_id.slice(0, 8)}
          {citation.document_id.length > 8 ? "…" : ""}
        </p>

        <p className="break-words text-muted-foreground">
          {location ?? "Course document"}
        </p>

        <p className="text-muted-foreground">
          {!request
            ? "Cited version unavailable"
            : metadata === undefined
              ? "Loading document details..."
              : "Document unavailable or access restricted"}
        </p>
      </>
    );
  }

  const canPreview =
    getDocumentPreviewKind(metadata.original_filename, metadata.media_type) !==
    null;

  const actionClassName =
    "rounded-md border border-border px-2 py-1 text-xs font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring";

  return (
    <>
      <p title={metadata.title} className="break-words font-medium">
        {metadata.title}
      </p>

      <p className="break-words text-muted-foreground">
        {metadata.original_filename}
        {location && ` · ${location}`}
      </p>

      <p className="text-muted-foreground">Version {metadata.version_number}</p>

      <div className="flex flex-wrap items-center gap-2 pt-1">
        {canPreview && (
          <DocumentPreviewDialog
            documentId={metadata.document_id}
            versionId={metadata.version_id}
            pageStart={citation.page_start}
            title={metadata.title}
            filename={metadata.original_filename}
            className={actionClassName}
          />
        )}

        <a
          href={getDocumentContentUrl(
            metadata.document_id,
            metadata.version_id,
          )}
          download
          aria-label={`Download ${metadata.title}, version ${metadata.version_number}`}
          className={actionClassName}
        >
          Download
        </a>
      </div>
    </>
  );
}

function SourceList({
  sources,
  sourcePrefix,
}: {
  sources: CitationSource[];
  sourcePrefix: string;
}) {
  const documents = useCitationDocuments(sources);

  if (sources.length === 0) return null;

  return (
    <section
      aria-labelledby={`${sourcePrefix}-heading`}
      className="mt-3 border-t border-border/60 pt-3 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 id={`${sourcePrefix}-heading`} className="font-semibold">
          Sources
        </h3>

        <span className="text-muted-foreground">
          {sources.length} {sources.length === 1 ? "reference" : "references"}
        </span>
      </div>

      <ol className="mt-2 space-y-2">
        {sources.map(({ number, citation }) => {
          const externalUrl =
            citation.source_type === "external"
              ? getSafeCitationUrl(citation.url)
              : null;

          const request =
            citation.source_type === "internal"
              ? getCitationDocumentRequest(citation)
              : null;

          const metadata = request
            ? documents?.get(citationDocumentKey(request))
            : null;

          return (
            <li
              key={number}
              id={`${sourcePrefix}-${number}`}
              tabIndex={-1}
              className="flex min-w-0 scroll-m-2 items-start gap-2 rounded-md border border-border/60 bg-background/70 p-2 focus:outline-2 focus:outline-offset-2 focus:outline-ring"
            >
              <span
                aria-hidden="true"
                className="flex size-6 shrink-0 items-center justify-center rounded-md border border-border font-medium text-muted-foreground"
              >
                {number}
              </span>

              <div className="min-w-0 flex-1 space-y-1">
                {citation.source_type === "internal" ? (
                  <InternalDocumentSource
                    citation={citation}
                    metadata={metadata}
                  />
                ) : (
                  <>
                    {externalUrl ? (
                      <a
                        href={externalUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="break-words font-medium text-primary underline-offset-2 hover:underline"
                      >
                        {citation.title || externalUrl}
                      </a>
                    ) : (
                      <p className="break-words font-medium">
                        {citation.title || "External source"}
                      </p>
                    )}

                    <p className="break-all text-muted-foreground">
                      {externalUrl
                        ? new URL(externalUrl).hostname
                        : "Source link unavailable"}
                    </p>
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export default function AssistantMessageContent({
  message,
}: {
  message: ChatMessage;
}) {
  const sourcePrefix = useId();

  if (message.role === "user") {
    return (
      <div className="whitespace-pre-wrap [overflow-wrap:anywhere]">
        {message.content}
      </div>
    );
  }

  const claims = message.claims ?? [];
  const visibleClaims = getVisibleClaims(claims, message.evidenceStatus);

  if (visibleClaims.length === 0) {
    return <AssistantMarkdown content={message.content} />;
  }

  const { sources, referencesByClaim } = buildCitationIndex(
    visibleClaims,
    message.citations ?? [],
  );

  const hasUnresolvedClaim = visibleClaims.some(
    (claim) => claim.is_insufficient,
  );

  return (
    <div className="min-w-0 space-y-3">
      {hasUnresolvedClaim && <AssistantMarkdown content={message.content} />}

      {visibleClaims.map((claim) => {
        const references = referencesByClaim.get(claim.claim_id) ?? [];

        return (
          <div
            key={claim.claim_id}
            className={`min-w-0 ${
              hasUnresolvedClaim ? "border-t border-border/60 pt-2" : ""
            }`}
          >
            {claim.has_conflict && (
              <p className="mb-1 text-xs font-medium text-amber-700 dark:text-amber-400">
                {claim.is_insufficient
                  ? "Disputed claim — insufficient support"
                  : "Disputed claim"}
              </p>
            )}

            {!claim.has_conflict && claim.is_insufficient && (
              <p className="mb-1 text-xs font-medium text-muted-foreground">
                Unverified claim
              </p>
            )}

            <AssistantMarkdown
              content={claim.text}
              citationMarkers={
                references.length > 0 ? (
                  <CitationMarkers
                    references={references}
                    sourcePrefix={sourcePrefix}
                  />
                ) : undefined
              }
            />
          </div>
        );
      })}

      <SourceList sources={sources} sourcePrefix={sourcePrefix} />
    </div>
  );
}
