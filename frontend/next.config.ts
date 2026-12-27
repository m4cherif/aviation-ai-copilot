import type { NextConfig } from "next";

// A static export: `out/` can be served by any static host, without Node or Python.
// Set NEXT_PUBLIC_BASE_PATH (for example "/aviation-ai-copilot") to host it in a subfolder.
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  turbopack: { root: import.meta.dirname },
};

export default config;
