import { NextRequest, NextResponse } from "next/server";

export async function GET(
  request: NextRequest,
  {
    params,
  }: {
    params: Promise<{ documentId: string; versionId: string }>;
  },
) {
  const backendBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

  const { documentId, versionId } = await params;
  const download = request.nextUrl.searchParams.get("download") === "true";
  const validId = /^[A-Za-z0-9_-]{1,32}$/;

  if (!validId.test(documentId) || !validId.test(versionId)) {
    return NextResponse.json(
      { detail: "Invalid document version identifier." },
      { status: 400, headers: { "cache-control": "no-store" } },
    );
  }

  const targetUrl = new URL(
    `/api/v1/documents/${encodeURIComponent(documentId)}/versions/${encodeURIComponent(versionId)}${download ? "/download" : ""}`,
    backendBaseUrl,
  );

  try {
    const response = await fetch(targetUrl.toString(), {
      method: "GET",
      headers: {
        accept: download ? "*/*" : "application/json",
        cookie: request.headers.get("cookie") ?? "",
      },
      cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(10000)]),
    });

    const headers = new Headers({
      "content-type":
        response.headers.get("content-type") ?? "application/octet-stream",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff",
    });

    const disposition = response.headers.get("content-disposition");

    if (disposition) {
      headers.set("content-disposition", disposition);
    }

    return new NextResponse(await response.arrayBuffer(), {
      status: response.status,
      headers,
    });
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach document version service." },
      {
        status: 502,
        headers: { "cache-control": "no-store" },
      },
    );
  }
}
