import type { NextConfig } from "next";

// Panel ve API aynı kökenden sunulur: /api/v1/* istekleri backend'e aktarılır.
// Böylece CORS gerekmez ve httpOnly yenileme çerezi (path=/api/v1/auth) doğrudan çalışır.
const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` }];
  },
};

export default nextConfig;
