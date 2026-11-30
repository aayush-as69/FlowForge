// The Python (FastAPI) backend owns every /api/* route except /api/health.
const API = process.env.FLOWFORGE_API_URL || `http://127.0.0.1:${process.env.FLOWFORGE_API_PORT || 8000}`;

const dev = process.env.NODE_ENV !== "production";
// The Content-Security-Policy is set per request in src/proxy.js, because it carries a fresh nonce.

const SECURITY_HEADERS = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  ...(dev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]),
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default nextConfig;
