import type { NextConfig } from "next";

import { assertProductionEnv } from "./src/lib/required-env";

// Fail a production build that is missing variables, instead of deploying a site that 500s.
assertProductionEnv(process.env);

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  // On Vercel, /api is routed to the Python service before it reaches Next (D26, vercel.json).
  // Anywhere else (local development and the browser tests) Next passes it on to the API itself,
  // so the browser sees one origin in both places.
  async rewrites() {
    if (process.env.VERCEL) return [];
    const api = process.env.LOCAL_API_URL ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
