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
