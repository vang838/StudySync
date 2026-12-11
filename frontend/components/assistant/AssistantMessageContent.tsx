"use client";

import { useId } from "react";

import AssistantMarkdown from "./AssistantMarkdown";

import {
  buildCitationIndex,
  citationRelationshipLabel,
  formatCitationLocation,
  getSafeCitationUrl,
  getVisibleClaims,
  type ChatMessage,
  type CitationSource,
  type ClaimCitationReference,
} from "./assistant-citations.mts";

type CitationMarkersProps = {
  references: ClaimCitationReference[];
  sourcePrefix: string;
};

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

function SourceList({
  sources,
  sourcePrefix,
}: {
  sources: CitationSource[];
  sourcePrefix: string;
}) {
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
                  <>
                    <p
                      title={`Document ${citation.document_id}`}
                      className="break-words font-medium"
                    >
                      Document {citation.document_id.slice(0, 8)}
                      {citation.document_id.length > 8 ? "…" : ""}
                    </p>

                    <p className="break-words text-muted-foreground">
                      {formatCitationLocation(citation) ?? "Course document"}
                    </p>
                  </>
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
