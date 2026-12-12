import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

// The Python server (Step 23) listens on 127.0.0.1 with a random port, so the dev
// proxy target comes from VITE_BACKEND, e.g. VITE_BACKEND=http://127.0.0.1:52341.
const DEFAULT_BACKEND = "http://127.0.0.1:8000";

// Same isolation headers as the real local server (ADR-0005), so dev behaves like production.
const ISOLATION_HEADERS = {
  "Cross-Origin-Opener-Policy": "same-origin",
  "Cross-Origin-Embedder-Policy": "require-corp",
  "Cross-Origin-Resource-Policy": "same-origin",
};

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const backend = env.VITE_BACKEND ?? DEFAULT_BACKEND;

  return {
    // The Python server serves frontend/dist at the site root, so assets use absolute paths.
    base: "/",
    plugins: [react()],
    resolve: {
      // Import alphaTab's core module instead of the package entry. The entry (alphaTab.mjs) creates
      // its worker with `new URL("./alphaTab.worker.mjs", import.meta.url)`, which makes Vite emit a
      // 1.25 MB worker chunk that is never used (useWorkers is false). The core has the same API.
      alias: [
        {
          find: /^@coderline\/alphatab$/,
          replacement: resolve(import.meta.dirname, "node_modules/@coderline/alphatab/dist/alphaTab.core.mjs"),
        },
      ],
    },
    server: {
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      headers: ISOLATION_HEADERS,
      // changeOrigin rewrites Host to the backend address, which the server's Host check requires.
      // Headers (X-TabStudio-Token) and the ?t= query string are forwarded unchanged.
      proxy: {
        "/api": { target: backend, changeOrigin: true },
        "/media": { target: backend, changeOrigin: true },
      },
    },
    preview: { host: "127.0.0.1", port: 4173, strictPort: true, headers: ISOLATION_HEADERS },
    build: {
      // frontend/dist is exactly what paths.frontend_dir() returns in development.
      outDir: "dist",
      emptyOutDir: true,
      target: "es2022",
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
    },
  };
});
