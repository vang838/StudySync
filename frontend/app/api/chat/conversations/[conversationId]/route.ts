import { NextRequest, NextResponse } from "next/server";

type ConversationRouteContext = {
  params: Promise<{ conversationId: string }>;
};

async function forwardConversation(
  request: NextRequest,
  { params }: ConversationRouteContext,
  method: "GET" | "DELETE",
) {
  const { conversationId } = await params;
  if (!/^[0-9a-f]{32}$/.test(conversationId)) {
    return NextResponse.json(
      { detail: "Invalid conversation ID." },
      { status: 400 },
    );
  }

  const backendBaseUrl = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const targetUrl = new URL(
    `/api/v1/chat/conversations/${conversationId}`,
    backendBaseUrl,
  );
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 10000);

  try {
    const sessionToken = request.cookies.get("studysync_session")?.value;

    const response = await fetch(targetUrl.toString(), {
      method,
      headers: {
        accept: "application/json",
        ...(sessionToken
          ? { cookie: `studysync_session=${sessionToken}` }
          : {}),
      },
      signal: controller.signal,
      cache: "no-store",
    });

    if (response.status === 204) {
      return new NextResponse(null, {
        status: 204,
        headers: { "cache-control": "no-store" },
      });
    }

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
      {
        detail:
          method === "DELETE"
            ? "Unable to delete conversation."
            : "Unable to load conversation.",
      },
      { status: 502, headers: { "cache-control": "no-store" } },
    );
  } finally {
    clearTimeout(timeoutId);
  }
}

export async function GET(
  request: NextRequest,
  context: ConversationRouteContext,
) {
  return forwardConversation(request, context, "GET");
}

export async function DELETE(
  request: NextRequest,
  context: ConversationRouteContext,
) {
  return forwardConversation(request, context, "DELETE");
}
