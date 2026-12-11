"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { HugeiconsIcon } from "@hugeicons/react";
import { FileTextIcon, Upload01Icon } from "@hugeicons/core-free-icons";
import { Card, CardContent } from "@/components/ui/card";
import DocumentPreviewDialog from "@/components/documents/DocumentPreviewDialog";

import DocumentIngestionStatus, {
  useDocumentIngestionStatuses,
} from "./DocumentIngestionStatus";

import { parseIngestionStatus } from "./document-ingestion";

import {
  type LibraryDocument,
  filterDocuments,
  formatFileSize,
  getLatestDocuments,
  getPublicationLabel,
  supportsDocumentPreview,
} from "./document-library";

type AuthenticatedUser = {
  user_id: number;
};

type DocumentPublishResult = {
  document_id: string;
  is_published: boolean;
  is_published_by_current_user: boolean;
};

type DocumentDeleteResult = {
  document_id: string;
  deleted: boolean;
  storage_cleanup_status: "complete" | "partial";
};

async function requestJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...options,
    cache: "no-store",
  });

  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    if (response.status === 401) {
      throw new Error("Please sign in to access your documents.");
    }

    const detail =
      body &&
      typeof body === "object" &&
      "detail" in body &&
      typeof body.detail === "string"
        ? body.detail
        : `Request failed (HTTP ${response.status}).`;

    throw new Error(detail);
  }

  if (body === null) {
    throw new Error("The server returned an invalid response.");
  }

  return body as T;
}

export default function DocumentLibraryPage() {
  const [userId, setUserId] = useState<number | null>(null);
  const [documents, setDocuments] = useState<LibraryDocument[]>([]);
  const [search, setSearch] = useState("");
  const [courseFilter, setCourseFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const { statuses, paused } = useDocumentIngestionStatuses(
    loading || userId === null ? [] : documents,
    refreshKey,
  );

  useEffect(() => {
    const controller = new AbortController();

    async function loadDocuments() {
      try {
        const user = await requestJson<AuthenticatedUser>("/api/auth/me", {
          signal: controller.signal,
        });

        if (!Number.isInteger(user.user_id) || user.user_id <= 0) {
          throw new Error("Unable to verify your session.");
        }

        const data = await requestJson<LibraryDocument[]>(
          "/api/documents?published_only=false",
          { signal: controller.signal },
        );

        if (!Array.isArray(data)) {
          throw new Error("Invalid document data.");
        }

        if (controller.signal.aborted) return;

        setUserId(user.user_id);
        setDocuments(getLatestDocuments(data));
      } catch (loadError) {
        if (controller.signal.aborted) return;

        setUserId(null);
        setDocuments([]);
        setError(
          loadError instanceof Error
            ? loadError.message
            : "Unable to load your documents.",
        );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadDocuments();

    return () => controller.abort();
  }, [refreshKey]);

  const courseIds = [
    ...new Set(documents.map((document) => document.course_id)),
  ].sort((first, second) => first.localeCompare(second));

  const selectedCourse = courseIds.includes(courseFilter) ? courseFilter : "";

  const filteredDocuments = filterDocuments(documents, search, selectedCourse);

  const publishedCount = documents.filter(
    (document) => document.is_published_by_current_user,
  ).length;

  const readyCount = documents.filter(
    (document) => statuses.get(document.document_id)?.status === "ready",
  ).length;

  const allStatusesKnown = documents.every(
    (document) => statuses.get(document.document_id) != null,
  );

  function refreshDocuments() {
    setLoading(true);
    setError("");
    setNotice("");
    setRefreshKey((current) => current + 1);
  }

  async function retryIngestion(document: LibraryDocument) {
    if (busyId !== null || loading) return;

    const ingestion = statuses.get(document.document_id);

    if (ingestion?.status !== "failed") return;

    setBusyId(document.document_id);
    setError("");
    setNotice("");

    try {
      const data = await requestJson<unknown>(
        `/api/documents/${encodeURIComponent(document.document_id)}/ingestion/retry`,
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ job_id: ingestion.job_id }),
        },
      );

      const result = parseIngestionStatus(data, document.document_id);

      if (
        !result ||
        result.job_id !== ingestion.job_id ||
        result.status !== "queued"
      ) {
        throw new Error("Invalid ingestion retry response.");
      }

      setNotice(`"${document.title}" has been queued for processing again.`);
    } catch (retryError) {
      setError(
        retryError instanceof Error
          ? retryError.message
          : "Unable to retry document processing.",
      );
    } finally {
      // Refresh even after an uncertain response or a conflicting request.
      setLoading(true);
      setRefreshKey((current) => current + 1);
      setBusyId(null);
    }
  }

  async function changePublication(document: LibraryDocument) {
    if (busyId !== null || loading) return;

    const shouldPublish = !document.is_published_by_current_user;

    const confirmation = shouldPublish
      ? `Publish "${document.title}" to the course? Other users may access this document.`
      : `Make your copy of "${document.title}" private? Other published copies may remain available.`;

    if (!window.confirm(confirmation)) return;

    setBusyId(document.document_id);
    setError("");
    setNotice("");

    try {
      const result = await requestJson<DocumentPublishResult>(
        `/api/documents/${encodeURIComponent(document.document_id)}`,
        {
          method: "PATCH",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ is_published: shouldPublish }),
        },
      );

      if (
        result.document_id !== document.document_id ||
        typeof result.is_published !== "boolean" ||
        typeof result.is_published_by_current_user !== "boolean"
      ) {
        throw new Error("Invalid publication response.");
      }

      setDocuments((current) =>
        current.map((item) =>
          item.document_id === document.document_id
            ? {
                ...item,
                is_published: result.is_published,
                is_published_by_current_user:
                  result.is_published_by_current_user,
              }
            : item,
        ),
      );

      setNotice("Document publication updated.");
    } catch (publishError) {
      setError(
        publishError instanceof Error
          ? publishError.message
          : "Unable to update publication.",
      );
    } finally {
      setBusyId(null);
    }
  }

  async function removeDocument(document: LibraryDocument) {
    if (busyId !== null || loading) return;

    if (
      !window.confirm(
        `Remove "${document.title}" from your documents? This action cannot be undone.`,
      )
    )
      return;

    setBusyId(document.document_id);
    setError("");
    setNotice("");

    try {
      const result = await requestJson<DocumentDeleteResult>(
        `/api/documents/${encodeURIComponent(document.document_id)}`,
        { method: "DELETE" },
      );

      if (
        result.document_id !== document.document_id ||
        result.deleted !== true
      ) {
        throw new Error("The server did not confirm document removal.");
      }

      setDocuments((current) =>
        current.filter((item) => item.document_id !== document.document_id),
      );

      if (result.storage_cleanup_status === "partial") {
        setError(
          "Document removed, but some storage objects could not be deleted.",
        );
      } else {
        setNotice("Document removed successfully.");
      }
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Unable to remove the document.",
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
    <main className="h-full min-h-0 flex-1 overflow-y-auto bg-background px-6 py-8 text-foreground md:px-10">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 pb-10">
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm text-muted-foreground">Student workspace</p>
            <h1 className="font-heading mt-1 text-3xl font-bold">
              My Documents
            </h1>
            <p className="mt-2 text-sm text-muted-foreground">
              Find, organize, and manage your uploaded study materials.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={refreshDocuments}
              disabled={loading || busyId !== null}
              className="rounded-md border px-3 py-2 text-sm font-medium hover:bg-muted disabled:opacity-50"
            >
              {loading ? "Refreshing..." : "Refresh"}
            </button>

            {userId !== null && (
              <Link
                href={`/users/${userId}/uploads`}
                className="inline-flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
              >
                <HugeiconsIcon
                  icon={Upload01Icon}
                  size={16}
                  aria-hidden="true"
                />
                Upload document
              </Link>
            )}
          </div>
        </header>

        {error && (
          <p
            role="alert"
            className="rounded-md border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive"
          >
            {error}
          </p>
        )}

        {notice && (
          <p
            role="status"
            className="rounded-md border bg-muted/50 p-3 text-sm"
          >
            {notice}
          </p>
        )}

        <section
          aria-label="Document statistics"
          className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
        >
          {[
            { title: "Total documents", value: documents.length },
            { title: "Published by you", value: publishedCount },
            { title: "Courses with documents", value: courseIds.length },
            {
              title: "Ready for AI retrieval",
              value: allStatusesKnown ? readyCount : "—",
            },
          ].map((stat) => (
            <Card key={stat.title} className="gap-0">
              <CardContent>
                <p className="text-sm text-muted-foreground">{stat.title}</p>
                <p className="mt-2 text-3xl font-bold">
                  {loading || userId === null ? "—" : stat.value}
                </p>
              </CardContent>
            </Card>
          ))}
        </section>

        <section className="space-y-4" aria-label="Uploaded documents">
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_240px]">
            <div className="space-y-1">
              <label htmlFor="document-search" className="text-sm font-medium">
                Search documents
              </label>
              <input
                id="document-search"
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search by title, filename, or course"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="document-course" className="text-sm font-medium">
                Course
              </label>
              <select
                id="document-course"
                value={selectedCourse}
                onChange={(event) => setCourseFilter(event.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">All courses</option>
                {courseIds.map((courseId) => (
                  <option key={courseId} value={courseId}>
                    {courseId}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div aria-busy={loading}>
            {loading ? (
              <p role="status" className="text-sm text-muted-foreground">
                Loading your documents...
              </p>
            ) : userId === null ? (
              <p className="text-sm text-muted-foreground">
                Your document library is unavailable.
              </p>
            ) : documents.length === 0 ? (
              <Card>
                <CardContent className="space-y-3 text-center">
                  <HugeiconsIcon
                    icon={FileTextIcon}
                    size={32}
                    className="mx-auto text-muted-foreground"
                    aria-hidden="true"
                  />
                  <p className="font-medium">No documents uploaded yet.</p>
                  <p className="text-sm text-muted-foreground">
                    Upload course materials to start building your library.
                  </p>
                  <Link
                    href={`/users/${userId}/uploads`}
                    className="inline-block text-sm font-medium text-primary underline"
                  >
                    Upload your first document
                  </Link>
                </CardContent>
              </Card>
            ) : filteredDocuments.length === 0 ? (
              <div className="rounded-md border p-6 text-center">
                <p>No documents match your filters.</p>
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    setCourseFilter("");
                  }}
                  className="mt-2 text-sm font-medium text-primary underline"
                >
                  Clear filters
                </button>
              </div>
            ) : (
              <Card className="gap-0">
                <CardContent className="divide-y divide-foreground/10">
                  {filteredDocuments.map((document) => {
                    const documentUrl = `/api/documents/${encodeURIComponent(document.document_id)}`;
                    const ingestion = statuses.get(document.document_id);

                    return (
                      <article
                        key={document.document_id}
                        className="flex items-start gap-3 py-4 first:pt-0 last:pb-0"
                      >
                        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-background text-secondary">
                          <HugeiconsIcon
                            icon={FileTextIcon}
                            size={20}
                            aria-hidden="true"
                          />
                        </div>

                        <div className="min-w-0 flex-1 space-y-2">
                          <div className="flex flex-wrap items-start justify-between gap-2">
                            <h2 className="break-words font-semibold">
                              {document.title}
                            </h2>
                            <span className="rounded-md border bg-background px-2 py-1 text-xs">
                              {getPublicationLabel(document)}
                            </span>
                          </div>

                          <p className="break-all text-sm text-muted-foreground">
                            {document.original_filename}
                          </p>

                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                            <Link
                              href={`/courses/${encodeURIComponent(document.course_id)}`}
                              className="font-medium text-primary hover:underline"
                            >
                              {document.course_id}
                            </Link>
                            <span>
                              {formatFileSize(document.file_size_bytes)}
                            </span>
                            <time dateTime={document.created_at}>
                              {new Date(
                                document.created_at,
                              ).toLocaleDateString()}
                            </time>
                          </div>

                          <DocumentIngestionStatus
                            ingestion={ingestion}
                            paused={paused}
                          />

                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            {ingestion?.status === "failed" && (
                              <button
                                type="button"
                                disabled={busyId !== null || loading}
                                onClick={() => void retryIngestion(document)}
                                aria-label={`Retry processing ${document.title}`}
                                className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50"
                              >
                                Retry processing
                              </button>
                            )}

                            <a
                              href={documentUrl}
                              download
                              aria-label={`Download ${document.title}`}
                              className="rounded-md border bg-background px-3 py-1.5 text-xs font-medium hover:bg-muted"
                            >
                              Download
                            </a>

                            {supportsDocumentPreview(
                              document.original_filename,
                            ) && (
                              <DocumentPreviewDialog
                                documentId={document.document_id}
                                title={document.title}
                                filename={document.original_filename}
                                className="rounded-md border bg-background px-3 py-1.5 text-xs font-medium hover:bg-muted"
                              />
                            )}

                            <button
                              type="button"
                              disabled={busyId !== null}
                              onClick={() => void changePublication(document)}
                              className="rounded-md border bg-background px-3 py-1.5 text-xs font-medium hover:bg-muted disabled:opacity-50"
                            >
                              {document.is_published_by_current_user
                                ? "Make my copy private"
                                : "Publish"}
                            </button>

                            <button
                              type="button"
                              disabled={busyId !== null}
                              onClick={() => void removeDocument(document)}
                              className="rounded-md px-3 py-1.5 text-xs font-medium text-destructive hover:bg-destructive/10 disabled:opacity-50"
                            >
                              Remove
                            </button>
                          </div>

                          {busyId === document.document_id && (
                            <p
                              role="status"
                              className="text-xs text-muted-foreground"
                            >
                              Updating document...
                            </p>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </CardContent>
              </Card>
            )}
          </div>

          {!loading && userId !== null && (
            <p className="text-xs text-muted-foreground">
              Showing {filteredDocuments.length} of {documents.length}{" "}
              documents.
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
