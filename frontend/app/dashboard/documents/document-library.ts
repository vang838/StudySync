export type LibraryDocument = {
  document_id: string;
  version_id: string;
  course_id: string;
  title: string;
  original_filename: string;
  file_size_bytes: number;
  created_at: string;
  is_published: boolean;
  is_published_by_current_user: boolean;
};

export function getLatestDocuments(
  documents: LibraryDocument[],
): LibraryDocument[] {
  const sorted = [...documents].sort(
    (first, second) =>
      Date.parse(second.created_at) - Date.parse(first.created_at),
  );

  const unique = new Map<string, LibraryDocument>();

  for (const document of sorted) {
    if (!unique.has(document.document_id)) {
      unique.set(document.document_id, document);
    }
  }

  return [...unique.values()];
}

export function filterDocuments(
  documents: LibraryDocument[],
  search: string,
  courseId: string,
): LibraryDocument[] {
  const query = search.trim().toLowerCase();

  return documents.filter((document) => {
    if (courseId && document.course_id !== courseId) return false;

    const searchable = [
      document.title,
      document.original_filename,
      document.course_id,
    ]
      .join(" ")
      .toLowerCase();

    return !query || searchable.includes(query);
  });
}

export function getPublicationLabel(document: LibraryDocument): string {
  if (document.is_published_by_current_user) return "Published by you";
  if (document.is_published) return "Published to course";

  return "Private";
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function supportsDocumentPreview(filename: string): boolean {
  return /\.(pdf|txt)$/i.test(filename);
}
