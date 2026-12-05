/** Vite dev/build config: React plugin + dev proxy of /documents to the FastAPI backend. */
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const target = process.env.VITE_API_TARGET || "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/documents": { target, changeOrigin: true } },
  },
});
