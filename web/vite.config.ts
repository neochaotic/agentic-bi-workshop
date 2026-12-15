import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// In development the Go server runs on :8080 and Vite proxies the API to it.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8080" } },
  build: { chunkSizeWarningLimit: 1000 },
  test: { environment: "jsdom" },
});
