"use client";

import Image from "next/image";
import { useEffect, useId, useRef, useState } from "react";

import {
  getDocumentContentUrl,
  getDocumentPreviewKind,
  getPdfPreviewUrl,
} from "./document-preview.mts";

type DocumentPreviewDialogProps = {
  documentId: string;
  versionId?: string;
  pageStart?: number | null;
  title: string;
  filename: string;
  className?: string;
};

type PreviewContent =
  | { kind: "pdf"; url: string }
  | { kind: "image"; url: string }
  | { kind: "text"; url: string; text: string };

export default function DocumentPreviewDialog({
  documentId,
  versionId,
  pageStart,
  title,
  filename,
  className,
}: DocumentPreviewDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<PreviewContent | null>(null);
  const [error, setError] = useState("");

  const documentUrl = getDocumentContentUrl(documentId, versionId);
  const previewUrl = getDocumentContentUrl(documentId, versionId, true);

  useEffect(() => {
    if (!open) return;

    const controller = new AbortController();
    let objectUrl: string | undefined;

    async function loadPreview() {
      try {
        const response = await fetch(previewUrl, {
          cache: "no-store",
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(
            `Unable to load document preview (HTTP ${response.status}).`,
          );
        }

        const kind = getDocumentPreviewKind(
          filename,
          response.headers.get("content-type") ?? "",
        );

        if (!kind) {
          throw new Error(
            "This document cannot be previewed safely. Download it instead.",
          );
        }

        if (kind === "text") {
          const text = await response.text();

          if (controller.signal.aborted) return;

          objectUrl = URL.createObjectURL(
            new Blob([text], { type: "text/plain;charset=utf-8" }),
          );

          setPreview({ kind, url: objectUrl, text });
        } else {
          const blob = await response.blob();

          if (controller.signal.aborted) return;

          objectUrl = URL.createObjectURL(blob);
          setPreview({ kind, url: objectUrl });
        }
      } catch (previewError) {
        if (controller.signal.aborted) return;

        setError(
          previewError instanceof Error
            ? previewError.message
            : "Unable to load document preview.",
        );
      }
    }

    void loadPreview();

    return () => {
      controller.abort();

      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [open, previewUrl, filename]);

  function openPreview() {
    const dialog = dialogRef.current;

    if (!dialog || dialog.open) return;

    setPreview(null);
    setError("");

    dialog.showModal();
    setOpen(true);
  }

  function closePreview() {
    dialogRef.current?.close();
  }

  const displayedPreviewUrl =
    preview?.kind === "pdf"
      ? getPdfPreviewUrl(preview.url, pageStart)
      : preview?.url;

  return (
    <>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={`Preview ${title}`}
        onClick={openPreview}
        className={className}
      >
        Preview
      </button>

      <dialog
        ref={dialogRef}
        aria-labelledby={titleId}
        onClose={() => setOpen(false)}
        className="m-auto max-h-[90dvh] w-[calc(100%_-_2rem)] max-w-5xl overflow-hidden rounded-xl border border-border bg-background p-0 text-foreground shadow-2xl backdrop:bg-black/65"
      >
        <div className="flex h-[85dvh] min-h-0 flex-col">
          <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border bg-muted/40 px-4 py-3">
            <div className="min-w-0">
              <h2 id={titleId} className="truncate text-sm font-semibold">
                {title}
              </h2>
              <p className="truncate text-xs text-muted-foreground">
                {filename}
              </p>
            </div>

            <button
              type="button"
              onClick={closePreview}
              aria-label="Close document preview"
              className="flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-background text-xl leading-none hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              ×
            </button>
          </header>

          <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-4 py-2">
            <a
              href={documentUrl}
              download
              className="rounded-md border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted"
            >
              Download
            </a>

            {open && preview && preview.kind !== "image" && (
              <a
                href={displayedPreviewUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="rounded-md border border-border px-3 py-1.5 text-xs font-medium hover:bg-muted"
              >
                Open in new tab
              </a>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-auto bg-muted/20">
            {open &&
              (error ? (
                <div className="flex h-full items-center justify-center p-6">
                  <p
                    role="alert"
                    className="text-center text-sm text-destructive"
                  >
                    {error}
                  </p>
                </div>
              ) : preview === null ? (
                <div className="flex h-full items-center justify-center p-6">
                  <p role="status" className="text-sm text-muted-foreground">
                    Loading document preview...
                  </p>
                </div>
              ) : preview.kind === "pdf" ? (
                <iframe
                  src={displayedPreviewUrl}
                  title={`Document preview: ${title}`}
                  className="h-full w-full border-0"
                />
              ) : preview.kind === "image" ? (
                <div className="flex h-full items-center justify-center p-4">
                  <Image
                    src={preview.url}
                    alt={title}
                    width={1400}
                    height={1200}
                    unoptimized
                    className="max-h-full w-auto max-w-full object-contain"
                  />
                </div>
              ) : (
                <pre
                  tabIndex={0}
                  className="min-h-full whitespace-pre-wrap break-words p-4 font-mono text-sm"
                >
                  {preview.text}
                </pre>
              ))}
          </div>
        </div>
      </dialog>
    </>
  );
}
