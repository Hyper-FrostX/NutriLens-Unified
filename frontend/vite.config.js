import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

const gateway = process.env.LABELLENS_DEV_GATEWAY || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    fs: {
      allow: [
        fileURLToPath(new URL(".", import.meta.url)),
        fileURLToPath(new URL("../food/frontend/src", import.meta.url)),
      ],
    },
    proxy: { "/api": gateway, "/media": gateway, "/samples": gateway },
  },
});
