import { defineConfig } from "vite";

// COOP/COEP on every response, as the real local server will send (ADR-0005).
const isolation = {
  "Cross-Origin-Opener-Policy": "same-origin",
  "Cross-Origin-Embedder-Policy": "require-corp",
  "Cross-Origin-Resource-Policy": "same-origin",
};

export default defineConfig({
  server: { host: "127.0.0.1", port: 5174, strictPort: true, headers: isolation },
  preview: { host: "127.0.0.1", port: 5174, strictPort: true, headers: isolation },
  build: {
    target: "es2022",
    rollupOptions: { input: { main: "index.html", bench: "bench.html" } },
  },
  worker: { format: "es" },
});
