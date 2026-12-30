import type { NextConfig } from "next";

// The browser calls /api/... on this Next.js server, which forwards the call to the backend.
// So the browser talks to one address only and the backend needs no cross-origin (CORS) settings.
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  poweredByHeader: false, // don't tell visitors which framework runs the site
  experimental: {
    // Next.js passes on only the first 10 MB of a request body by default, which cuts off a file
    // upload (a 10 MB file is about 14 MB as base64). The backend still checks every body's size
    // itself: 14.2 MB for an upload, much less for everything else (app/core/security.py).
    proxyClientMaxBodySize: "15mb",
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
