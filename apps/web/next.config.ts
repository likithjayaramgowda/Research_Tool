import type { NextConfig } from "next";

import { assertProductionEnv } from "./src/lib/required-env";

// Fail a production build that is missing variables, instead of deploying a site that 500s.
assertProductionEnv(process.env);

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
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
