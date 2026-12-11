"use client";

import { useEffect, useId, useState } from "react";

import {
  MAX_SELECTED_DOCUMENTS,
  parseDocumentOptions,
  toggleDocumentSelection,
  unavailableSelectedDocuments,
  type DocumentContextOption,
  type DocumentContextStatus,
} from "./document-context.mts";

type DocumentContextSelectorProps = {
  courseId: string;
  selected: string[];
  locked: boolean;
  disabled: boolean;
  onChange: (selected: string[]) => void;
};

type OptionsResult =
  | { options: DocumentContextOption[]; error: null }
  | { options: []; error: string };

const STATUS_LABELS: Record<DocumentContextStatus, string> = {
  queued: "Queued",
  processing: "Processing",
  ready: "Ready",
  failed: "Failed",
  unavailable: "Unavailable",
};

function DocumentOptions({
  courseId,
  selected,
  locked,
  disabled,
  onChange,
}: DocumentContextSelectorProps) {
  const [result, setResult] = useState<OptionsResult | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadOptions() {
      try {
        const params = new URLSearchParams({ course_id: courseId });

        const response = await fetch(
          `/api/documents/context/options?${params}`,
          {
            cache: "no-store",
            signal: controller.signal,
          },
        );

        if (!response.ok) {
          throw new Error("Unable to load document options.");
        }

        const options = parseDocumentOptions(await response.json(), courseId);

        if (!controller.signal.aborted) {
          setResult({ options, error: null });
        }
      } catch {
        if (!controller.signal.aborted) {
          setResult({
            options: [],
            error: "Unable to load documents. Please refresh.",
          });
        }
      }
    }

    void loadOptions();

    return () => controller.abort();
  }, [courseId, refreshKey]);

  const unavailable =
    result && !result.error
      ? unavailableSelectedDocuments(selected, result.options)
      : [];

  function refreshOptions() {
    setResult(null);
    setRefreshKey((current) => current + 1);
  }

  return (
    <div className="space-y-2 border-t border-border px-3 py-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted-foreground">
          {selected.length}/{MAX_SELECTED_DOCUMENTS} selected
        </p>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={refreshOptions}
            disabled={result === null || disabled}
            className="text-xs font-medium text-primary hover:underline disabled:opacity-50"
          >
            Refresh
          </button>

          <button
            type="button"
            onClick={() => onChange([])}
            disabled={locked || disabled || selected.length === 0}
            className="text-xs font-medium text-primary hover:underline disabled:opacity-50"
          >
            Clear
          </button>
        </div>
      </div>

      {result === null ? (
        <p role="status" className="py-2 text-xs text-muted-foreground">
          Loading documents...
        </p>
      ) : result.error ? (
        <p role="alert" className="py-2 text-xs text-destructive">
          {result.error}
        </p>
      ) : result.options.length === 0 ? (
        <p className="py-2 text-xs text-muted-foreground">
          No accessible documents are available for this course.
        </p>
      ) : (
        <fieldset
          disabled={disabled || locked}
          className="max-h-44 min-w-0 space-y-1 overflow-y-auto"
        >
          <legend className="sr-only">Select documents for AI retrieval</legend>

          {result.options.map((option) => {
            const checked = selected.includes(option.document_id);
            const unavailable = option.status !== "ready";
            const limitReached = selected.length >= MAX_SELECTED_DOCUMENTS;

            return (
              <label
                key={option.document_id}
                className="flex min-w-0 items-start gap-2 rounded-md px-1 py-1.5 hover:bg-muted/60"
              >
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!checked && (unavailable || limitReached)}
                  onChange={() =>
                    onChange(
                      toggleDocumentSelection(
                        selected,
                        option,
                        locked || disabled,
                      ),
                    )
                  }
                  className="mt-1 size-4 shrink-0 accent-primary"
                />

                <span className="min-w-0 flex-1">
                  <span className="block break-words text-xs font-medium">
                    {option.title}
                  </span>
                  <span className="block break-all text-xs text-muted-foreground">
                    {option.original_filename}
                  </span>
                </span>

                <span
                  className={`shrink-0 text-xs ${
                    option.status === "ready"
                      ? "text-emerald-700 dark:text-emerald-400"
                      : option.status === "failed"
                        ? "text-destructive"
                        : "text-muted-foreground"
                  }`}
                >
                  {STATUS_LABELS[option.status]}
                </span>
              </label>
            );
          })}
        </fieldset>
      )}

      {unavailable.length > 0 && (
        <div role="alert" className="space-y-1 text-xs text-destructive">
          <p>
            {unavailable.length} selected document(s) are no longer ready or
            accessible.
          </p>
          <p>
            {locked
              ? "Refresh or start a new chat with available documents."
              : "Clear or remove the unavailable selections before sending."}
          </p>
          {!locked && !disabled && (
            <button
              type="button"
              onClick={() =>
                onChange(selected.filter((id) => !unavailable.includes(id)))
              }
              className="font-medium underline underline-offset-2"
            >
              Remove unavailable selections
            </button>
          )}
        </div>
      )}

      {selected.length >= MAX_SELECTED_DOCUMENTS && (
        <p className="text-xs text-muted-foreground">
          Maximum document selection reached.
        </p>
      )}
    </div>
  );
}

export default function DocumentContextSelector(
  props: DocumentContextSelectorProps,
) {
  const { selected, locked, disabled, courseId } = props;
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();

  if (!courseId) return null;

  return (
    <div className="mt-2 overflow-hidden rounded-md border border-input">
      <button
        type="button"
        aria-expanded={expanded}
        aria-controls={panelId}
        onClick={() => setExpanded((current) => !current)}
        disabled={disabled}
        className="flex w-full min-w-0 items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-muted disabled:opacity-50"
      >
        <span className="font-medium">Document context</span>

        <span className="flex shrink-0 items-center gap-2 text-muted-foreground">
          {selected.length ? `${selected.length} selected` : "All available"}
          <span aria-hidden="true">{expanded ? "▴" : "▾"}</span>
        </span>
      </button>

      <div id={panelId} hidden={!expanded}>
        {expanded && <DocumentOptions key={courseId} {...props} />}
      </div>

      <p className="border-t border-border px-3 py-2 text-xs text-muted-foreground">
        {locked
          ? "Start a new chat to change document context."
          : selected.length > 0
            ? "Retrieval is limited to your selected documents."
            : "Uses all accessible, indexed course documents."}
      </p>
    </div>
  );
}
