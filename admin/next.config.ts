import type { NextConfig } from "next";

// The browser calls /api/... on this Next.js server, which forwards the call to the admin backend
// (app/admin_main.py, port 8010 locally). The founders' backend on port 8000 has no admin routes.
const backendUrl = process.env.ADMIN_BACKEND_URL ?? "http://127.0.0.1:8010";

const nextConfig: NextConfig = {
  poweredByHeader: false, // don't tell visitors which framework runs the site
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
