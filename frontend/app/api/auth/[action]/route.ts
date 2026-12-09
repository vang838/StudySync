import { NextRequest, NextResponse } from 'next/server';

const ALLOWED_AUTH_ACTIONS = new Set([
  'signup',
  'login',
  'forgotpassword',
  'resetpassword',
  'logout',
]);

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ action: string }> },
) {
  const { action } = await params;
  if (!ALLOWED_AUTH_ACTIONS.has(action)) {
    return NextResponse.json({ detail: 'Unsupported auth action.' }, { status: 404 });
  }

  const backendBaseUrl = process.env.API_BASE_URL ?? 'http://127.0.0.1:8000';
  const targetUrl = new URL(`/api/v1/auth/${action}`, backendBaseUrl);
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 10000);

  try {
    const payload = await request.text();
    const response = await fetch(targetUrl.toString(), {
      method: 'POST',
      headers: {
        'content-type': request.headers.get('content-type') ?? 'application/json',
        accept: 'application/json',
      },
      body: payload,
      signal: controller.signal,
      cache: 'no-store',
    });

    const text = await response.text();
    const nextResponse = new NextResponse(response.status === 204 ? null : text, {
      status: response.status,
      headers: {
        'content-type': response.headers.get('content-type') ?? 'application/json',
      },
    });
    const retryAfter = response.headers.get('retry-after');

    if (retryAfter !== null) {
      nextResponse.headers.set('Retry-After', retryAfter);
    }

    nextResponse.headers.set('Cache-Control', 'no-store');

    if (action === 'login' || action === 'signup') {
      const body = JSON.parse(text) as { access_token?: string };
      if (body.access_token) {
        nextResponse.cookies.set('studysync_session', body.access_token, {
          httpOnly: true,
          sameSite: 'lax',
          secure: process.env.NODE_ENV === 'production',
          path: '/',
          maxAge: 60 * 60 * 24 * 7,
        });
      }
    } else if (
      action === 'logout' ||
      (action === 'resetpassword' && response.ok)
    ) {
      nextResponse.cookies.delete('studysync_session');
    }
    return nextResponse;
  } catch {
    return NextResponse.json(
      { detail: 'Unable to reach backend auth service.' },
      { status: 502 },
    );
  } finally {
    clearTimeout(timeoutId);
  }
}
