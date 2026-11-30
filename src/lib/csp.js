// Content-Security-Policy with a per-request nonce, so inline scripts need no blanket 'unsafe-inline'.
export function buildCsp(nonce, dev = false) {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    // Next.js and Tailwind emit inline style attributes; styles cannot run code, so this is the smaller risk.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
  ].join("; ");
}

export function makeNonce() {
  return btoa(crypto.randomUUID());
}

export const PROTECTED_PREFIXES = ["/dashboard", "/functions", "/workflows", "/approvals", "/exceptions", "/integrations", "/policies", "/vendors", "/audit", "/builder", "/analytics", "/action-center"];

export function isProtected(pathname) {
  return PROTECTED_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}
