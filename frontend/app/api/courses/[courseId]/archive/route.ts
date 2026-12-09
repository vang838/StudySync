import { NextRequest, NextResponse } from "next/server";

async function proxyArchiveRequest(
  request: NextRequest,
  params: Promise<{ courseId: string }>,
  method: "POST" | "DELETE",
) {
  const backendBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const incomingUrl = new URL(request.url);
  const { courseId } = await params;
  const normalizedCourseId = decodeURIComponent(courseId);
  const targetUrl = new URL(
    `/api/v1/courses/${encodeURIComponent(normalizedCourseId)}/archive`,
    backendBaseUrl,
  );
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 10000);

  incomingUrl.searchParams.forEach((value, key) => {
    targetUrl.searchParams.set(key, value);
  });

  try {
    const response = await fetch(targetUrl.toString(), {
      method,
      headers: {
        accept: "application/json",
        cookie: request.headers.get("cookie") ?? "",
      },
      signal: controller.signal,
      cache: "no-store",
    });

    const text = await response.text();
    return new NextResponse(text, {
      status: response.status,
      headers: {
        "content-type":
          response.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach backend courses service." },
      { status: 502 },
    );
  } finally {
    clearTimeout(timeoutId);
  }
}

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ courseId: string }> },
) {
  return proxyArchiveRequest(request, params, "POST");
}

export async function DELETE(
  request: NextRequest,
  { params }: { params: Promise<{ courseId: string }> },
) {
  return proxyArchiveRequest(request, params, "DELETE");
}
