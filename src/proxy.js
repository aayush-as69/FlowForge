import { NextResponse } from "next/server";
import { buildCsp, isProtected, makeNonce } from "@/lib/csp";

// Runs on every page request: (1) sends unauthenticated visitors of app pages to /login (real authorization is
// enforced server-side by the Python API on every call) and (2) attaches a Content-Security-Policy with a fresh nonce.
export function proxy(request) {
  const { pathname } = request.nextUrl;
  if (isProtected(pathname) && !request.cookies.get("ff_session")) {
    const url = new URL("/login", request.url);
    url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  const nonce = makeNonce();
  const csp = buildCsp(nonce, process.env.NODE_ENV !== "production");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("content-security-policy", csp); // Next.js reads the nonce from here and applies it to its own scripts
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  // Pages only: not the API (served by FastAPI), static assets or images.
  matcher: [{ source: "/((?!api/|_next/static|_next/image|favicon.ico|.*\\.(?:png|jpg|jpeg|svg|webp|ico|txt)$).*)", missing: [{ type: "header", key: "next-router-prefetch" }] }],
};
