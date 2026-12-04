import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const api = process.env.API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: true, port: Number(process.env.PORT ?? 5173), allowedHosts: true, proxy: { "/api": api } },
  preview: { host: true, port: Number(process.env.PORT ?? 4173), allowedHosts: true, proxy: { "/api": api } },
  build: { chunkSizeWarningLimit: 1600 },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
