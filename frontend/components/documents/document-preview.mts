export type DocumentPreviewKind = "pdf" | "text" | "image";

export function getDocumentPreviewKind(
  filename: string,
  contentType: string,
): DocumentPreviewKind | null {
  const extension = filename.slice(filename.lastIndexOf(".")).toLowerCase();
  const mediaType = contentType.split(";")[0].trim().toLowerCase();

  switch (extension) {
    case ".pdf":
      return mediaType === "application/pdf" ? "pdf" : null;

    case ".txt":
      return mediaType === "text/plain" ? "text" : null;

    case ".csv":
      return ["text/plain", "text/csv", "application/csv"].includes(mediaType)
        ? "text"
        : null;

    case ".png":
      return mediaType === "image/png" ? "image" : null;

    case ".jpg":
    case ".jpeg":
      return mediaType === "image/jpeg" ? "image" : null;

    case ".webp":
      return mediaType === "image/webp" ? "image" : null;

    case ".gif":
      return mediaType === "image/gif" ? "image" : null;

    case ".svg":
      return mediaType === "image/svg+xml" ? "image" : null;

    default:
      return null;
  }
}

export function getDocumentVersionUrl(
  documentId: string,
  versionId: string,
): string {
  return `/api/documents/${encodeURIComponent(documentId)}/versions/${encodeURIComponent(versionId)}`;
}

export function getDocumentContentUrl(
  documentId: string,
  versionId?: string,
  preview = false,
): string {
  if (versionId !== undefined) {
    return `${getDocumentVersionUrl(documentId, versionId)}?download=true`;
  }

  const url = `/api/documents/${encodeURIComponent(documentId)}`;

  return preview ? `${url}?preview=true` : url;
}

export function getPdfPreviewUrl(
  url: string,
  pageStart?: number | null,
): string {
  if (
    typeof pageStart !== "number" ||
    !Number.isSafeInteger(pageStart) ||
    pageStart < 1
  ) {
    return url;
  }

  return `${url}#page=${pageStart}`;
}
