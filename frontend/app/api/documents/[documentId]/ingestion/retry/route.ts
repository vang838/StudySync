import { NextRequest, NextResponse } from "next/server";

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ documentId: string }> },
) {
  const backendBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const { documentId } = await params;

  const targetUrl = new URL(
    `/api/v1/documents/${encodeURIComponent(documentId)}/ingestion/retry`,
    backendBaseUrl,
  );

  const contentType = request.headers
    .get("content-type")
    ?.split(";")[0]
    .trim()
    .toLowerCase();

  if (contentType !== "application/json") {
    return NextResponse.json(
      { detail: "Content-Type must be application/json." },
      {
        status: 415,
        headers: { "cache-control": "no-store" },
      },
    );
  }

  try {
    const response = await fetch(targetUrl.toString(), {
      method: "POST",
      headers: {
        accept: "application/json",
        "content-type": "application/json",
        cookie: request.headers.get("cookie") ?? "",
      },
      body: await request.text(),
      cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(10000)]),
    });

    return new NextResponse(await response.text(), {
      status: response.status,
      headers: {
        "content-type":
          response.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach backend ingestion retry service." },
      {
        status: 502,
        headers: { "cache-control": "no-store" },
      },
    );
  }
}
