import type { NextRequest } from "next/server";
import { appendForwardedFor } from "@/lib/forwarded-for.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type RouteContext = { params: Promise<{ path: string[] }> };

async function proxy(request: NextRequest, context: RouteContext): Promise<Response> {
  const { path } = await context.params;
  const baseUrl = (process.env.AGENT_API_URL || "http://localhost:8000").replace(
    /\/$/,
    ""
  );
  const upstreamPath = path.map((part) => encodeURIComponent(part)).join("/");
  const target = new URL(`${baseUrl}/${upstreamPath}`);
  target.search = request.nextUrl.search;

  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  if (contentType) headers.set("content-type", contentType);
  if (accept) headers.set("accept", accept);
  const forwardedFor = appendForwardedFor(
    request.headers.get("x-forwarded-for"),
    request.headers.get("x-real-ip")
  );
  if (forwardedFor) headers.set("X-Forwarded-For", forwardedFor);
  const apiKey = process.env.API_AUTH_KEY;
  if (apiKey) headers.set("X-API-Key", apiKey);

  const method = request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD" ? undefined : await request.text();
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: body || undefined,
      cache: "no-store",
      signal: request.signal,
    });
  } catch {
    return Response.json(
      { error: "Agent API unavailable", error_id: "upstream_unavailable" },
      { status: 502 }
    );
  }

  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "retry-after", "x-session-id"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  if (responseHeaders.get("content-type")?.includes("text/event-stream")) {
    responseHeaders.set("cache-control", "no-cache, no-transform");
    responseHeaders.set("x-accel-buffering", "no");
  }
  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const DELETE = proxy;
