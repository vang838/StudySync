"use client";

import { useEffect, useState } from "react";

import type { LibraryDocument } from "./document-library";
import {
  type DocumentIngestion,
  getIngestionPresentation,
  isIngestionPending,
  parseIngestionStatus,
} from "./document-ingestion";

const POLL_INTERVAL_MS = 5000;
const MAX_POLL_ROUNDS = 12;
const MAX_CONCURRENT_REQUESTS = 4;

type IngestionSnapshot = {
  scope: string;
  statuses: Map<string, DocumentIngestion | null>;
  paused: boolean;
};

type DocumentIngestionStatusProps = {
  ingestion: DocumentIngestion | null | undefined;
  paused: boolean;
};

async function fetchIngestionStatus(
  documentId: string,
  signal: AbortSignal,
): Promise<DocumentIngestion | null> {
  try {
    const response = await fetch(
      `/api/documents/${encodeURIComponent(documentId)}/ingestion`,
      {
        cache: "no-store",
        signal,
      },
    );

    if (!response.ok) return null;

    const data: unknown = await response.json();

    return parseIngestionStatus(data, documentId);
  } catch {
    return null;
  }
}

export function useDocumentIngestionStatuses(
  documents: LibraryDocument[],
  refreshKey: number,
) {
  const documentKeys = JSON.stringify(
    documents
      .map((document) => [document.document_id, document.version_id])
      .sort((first, second) => first[0].localeCompare(second[0])),
  );

  const scope = JSON.stringify([refreshKey, documentKeys]);

  const [snapshot, setSnapshot] = useState<IngestionSnapshot>({
    scope: "",
    statuses: new Map(),
    paused: false,
  });

  useEffect(() => {
    const controller = new AbortController();

    const keys = JSON.parse(documentKeys) as [string, string][];

    let pendingIds = keys.map(([documentId]) => documentId);
    let rounds = 0;
    let timeout: number | undefined;

    const statuses = new Map<string, DocumentIngestion | null>();

    async function poll() {
      if (controller.signal.aborted) return;

      const nextPending: string[] = [];

      for (
        let offset = 0;
        offset < pendingIds.length;
        offset += MAX_CONCURRENT_REQUESTS
      ) {
        const batch = pendingIds.slice(
          offset,
          offset + MAX_CONCURRENT_REQUESTS,
        );

        const results = await Promise.all(
          batch.map(async (documentId) => ({
            documentId,
            ingestion: await fetchIngestionStatus(
              documentId,
              controller.signal,
            ),
          })),
        );

        if (controller.signal.aborted) return;

        for (const { documentId, ingestion } of results) {
          statuses.set(documentId, ingestion);

          if (isIngestionPending(ingestion)) {
            nextPending.push(documentId);
          }
        }

        setSnapshot({
          scope,
          statuses: new Map(statuses),
          paused: false,
        });
      }

      pendingIds = nextPending;
      rounds += 1;

      if (controller.signal.aborted || pendingIds.length === 0) {
        return;
      }

      if (rounds >= MAX_POLL_ROUNDS) {
        setSnapshot({
          scope,
          statuses: new Map(statuses),
          paused: true,
        });

        return;
      }

      timeout = window.setTimeout(() => {
        void poll();
      }, POLL_INTERVAL_MS);
    }

    if (pendingIds.length > 0) {
      void poll();
    }

    return () => {
      controller.abort();

      if (timeout !== undefined) {
        window.clearTimeout(timeout);
      }
    };
  }, [documentKeys, scope]);

  return {
    statuses:
      snapshot.scope === scope
        ? snapshot.statuses
        : new Map<string, DocumentIngestion | null>(),
    paused: snapshot.scope === scope && snapshot.paused,
  };
}

export default function DocumentIngestionStatus({
  ingestion,
  paused,
}: DocumentIngestionStatusProps) {
  const presentation = getIngestionPresentation(ingestion);

  const toneClasses = {
    neutral: "bg-muted text-muted-foreground",
    processing: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300",
    success:
      "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
    error: "bg-destructive/10 text-destructive",
  };

  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <span
        className={[
          "inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium",
          toneClasses[presentation.tone],
        ].join(" ")}
      >
        {presentation.tone === "processing" && (
          <span
            className="size-2 rounded-full bg-current motion-safe:animate-pulse"
            aria-hidden="true"
          />
        )}

        {presentation.label}
      </span>

      <span className="text-xs text-muted-foreground">
        {presentation.description}

        {paused &&
          isIngestionPending(ingestion) &&
          " Automatic refresh paused; use Refresh to continue."}
      </span>
    </div>
  );
}
