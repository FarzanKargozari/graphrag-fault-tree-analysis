import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// Dev: Vite on :5173 proxies /api → FastAPI on :8050 (run `make dashboard-api`).
// Build: emits to ./dist, which FastAPI serves in production.
export default defineConfig({
    plugins: [react()],
    server: {
        port: 5173,
        proxy: {
            "/api": {
                target: "http://localhost:8050",
                changeOrigin: true,
            },
        },
    },
    build: {
        outDir: "dist",
        chunkSizeWarningLimit: 1500,
    },
});
