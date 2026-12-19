import type { NextConfig } from "next";

// The browser calls /api/... on this Next.js server, which forwards the call to the backend.
// So the browser talks to one address only and the backend needs no cross-origin (CORS) settings.
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  poweredByHeader: false, // don't tell visitors which framework runs the site
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
