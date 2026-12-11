export type IngestionStatus = "queued" | "processing" | "ready" | "failed";

export type DocumentIngestion = {
  document_id: string;
  job_id: string;
  status: IngestionStatus;
  current_stage: string | null;
  retry_count: number;
  failure_code: string | null;
  completed_at: string | null;
};

export type IngestionPresentation = {
  label: string;
  description: string;
  tone: "neutral" | "processing" | "success" | "error";
};

export function parseIngestionStatus(
  value: unknown,
  documentId: string,
): DocumentIngestion | null {
  if (!value || typeof value !== "object") return null;

  const data = value as Record<string, unknown>;

  if (
    data.document_id !== documentId ||
    typeof data.job_id !== "string" ||
    (data.status !== "queued" &&
      data.status !== "processing" &&
      data.status !== "ready" &&
      data.status !== "failed") ||
    (data.current_stage !== null && typeof data.current_stage !== "string") ||
    typeof data.retry_count !== "number" ||
    !Number.isInteger(data.retry_count) ||
    data.retry_count < 0 ||
    (data.failure_code !== null && typeof data.failure_code !== "string") ||
    (data.completed_at !== null && typeof data.completed_at !== "string")
  ) {
    return null;
  }

  return {
    document_id: data.document_id,
    job_id: data.job_id,
    status: data.status,
    current_stage: data.current_stage,
    retry_count: data.retry_count,
    failure_code: data.failure_code,
    completed_at: data.completed_at,
  };
}

export function isIngestionPending(
  ingestion: DocumentIngestion | null | undefined,
): boolean {
  return ingestion?.status === "queued" || ingestion?.status === "processing";
}

export function getIngestionPresentation(
  ingestion: DocumentIngestion | null | undefined,
): IngestionPresentation {
  if (ingestion === undefined) {
    return {
      label: "Checking status",
      description: "Retrieving document ingestion status.",
      tone: "neutral",
    };
  }

  if (ingestion === null) {
    return {
      label: "Status unavailable",
      description: "Use Refresh to check the ingestion status again.",
      tone: "neutral",
    };
  }

  switch (ingestion.status) {
    case "queued":
      return {
        label: "Queued",
        description:
          ingestion.retry_count > 0
            ? "Waiting for another processing attempt."
            : "Waiting for the ingestion worker.",
        tone: "neutral",
      };

    case "processing":
      return {
        label: "Processing",
        description:
          ingestion.current_stage === "chunked"
            ? "Preparing embeddings and vector indexing."
            : "Extracting and preparing document content.",
        tone: "processing",
      };

    case "ready":
      return {
        label: "Ready",
        description: "Indexed and available for AI retrieval.",
        tone: "success",
      };

    case "failed":
      return {
        label: "Failed",
        description: "Document processing failed.",
        tone: "error",
      };
  }
}
