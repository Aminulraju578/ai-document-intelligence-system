import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function GET(request: NextRequest) {
  const apiKey = process.env.API_SECRET_KEY;
  if (!apiKey) {
    return NextResponse.json(
      { detail: "Server API_SECRET_KEY is not configured." },
      { status: 500 }
    );
  }

  try {
    const targetUrl = `${BACKEND_URL}/api/documents${request.nextUrl.search}`;
    const upstream = await fetch(targetUrl, {
      method: "GET",
      headers: {
        "X-API-Key": apiKey,
      },
      cache: "no-store",
    });

    const contentType = upstream.headers.get("content-type") || "application/json";
    const text = await upstream.text();
    return new NextResponse(text, {
      status: upstream.status,
      headers: { "Content-Type": contentType },
    });
  } catch {
    return NextResponse.json(
      { detail: "Unable to reach backend document service." },
      { status: 502 }
    );
  }
}
