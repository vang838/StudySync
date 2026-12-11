export const MAX_SELECTED_DOCUMENTS = 20;

export type DocumentContextStatus =
  | "queued"
  | "processing"
  | "ready"
  | "failed"
  | "unavailable";

export type DocumentContextOption = {
  document_id: string;
  version_id: string;
  course_id: string;
  title: string;
  original_filename: string;
  status: DocumentContextStatus;
};

const DOCUMENT_STATUSES: ReadonlySet<unknown> = new Set([
  "queued",
  "processing",
  "ready",
  "failed",
  "unavailable",
]);

function isDocumentId(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.length <= 32 &&
    value === value.trim()
  );
}

export function parseDocumentScope(value: unknown): string[] {
  if (value === null) return [];

  if (
    !Array.isArray(value) ||
    value.length === 0 ||
    value.length > MAX_SELECTED_DOCUMENTS ||
    !value.every(isDocumentId)
  ) {
    throw new Error("Invalid conversation document scope.");
  }

  return [...new Set(value)].sort();
}

export function parseDocumentOptions(
  value: unknown,
  courseId: string,
): DocumentContextOption[] {
  if (!Array.isArray(value)) {
    throw new Error("Invalid document options response.");
  }

  const options = new Map<string, DocumentContextOption>();

  for (const item of value) {
    if (!item || typeof item !== "object") {
      throw new Error("Invalid document option.");
    }

    if (
      !isDocumentId(item.document_id) ||
      !isDocumentId(item.version_id) ||
      item.course_id !== courseId ||
      typeof item.title !== "string" ||
      typeof item.original_filename !== "string" ||
      !DOCUMENT_STATUSES.has(item.status) ||
      options.has(item.document_id)
    ) {
      throw new Error("Invalid document option.");
    }

    options.set(item.document_id, {
      document_id: item.document_id,
      version_id: item.version_id,
      course_id: item.course_id,
      title: item.title,
      original_filename: item.original_filename,
      status: item.status,
    });
  }

  return [...options.values()].sort(
    (first, second) =>
      first.title.localeCompare(second.title) ||
      first.document_id.localeCompare(second.document_id),
  );
}

export function toggleDocumentSelection(
  selected: string[],
  option: DocumentContextOption,
  locked: boolean,
): string[] {
  if (locked) return selected;

  if (selected.includes(option.document_id)) {
    return selected.filter((id) => id !== option.document_id);
  }

  if (option.status !== "ready" || selected.length >= MAX_SELECTED_DOCUMENTS) {
    return selected;
  }

  return [...selected, option.document_id].sort();
}

export function sameDocumentScope(
  selected: string[],
  returnedScope: unknown,
): boolean {
  const normalized = parseDocumentScope(returnedScope);

  return (
    selected.length === normalized.length &&
    [...selected].sort().every((id, index) => id === normalized[index])
  );
}

export function documentScopePayload(selected: string[]): {
  document_ids?: string[];
} {
  return selected.length ? { document_ids: parseDocumentScope(selected) } : {};
}

export function unavailableSelectedDocuments(
  selected: string[],
  options: DocumentContextOption[],
): string[] {
  const readyIds = new Set(
    options
      .filter((option) => option.status === "ready")
      .map((option) => option.document_id),
  );

  return selected.filter((id) => !readyIds.has(id));
}
