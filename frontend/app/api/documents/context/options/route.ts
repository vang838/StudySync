import { NextRequest, NextResponse } from "next/server";

export async function GET(request: NextRequest) {
  const backendBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

  const courseId = request.nextUrl.searchParams.get("course_id")?.trim();

  if (!courseId) {
    return NextResponse.json(
      { detail: "Course ID is required." },
      { status: 400, headers: { "cache-control": "no-store" } },
    );
  }

  const targetUrl = new URL(
    "/api/v1/documents/context/options",
    backendBaseUrl,
  );

  targetUrl.searchParams.set("course_id", courseId);

  try {
    const response = await fetch(targetUrl.toString(), {
      method: "GET",
      headers: {
        accept: "application/json",
        cookie: request.headers.get("cookie") ?? "",
      },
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
      { detail: "Unable to reach backend document context service." },
      { status: 502, headers: { "cache-control": "no-store" } },
    );
  }
}
