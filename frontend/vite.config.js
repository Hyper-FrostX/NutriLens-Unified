import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const gateway = process.env.LABELLENS_DEV_GATEWAY || "http://127.0.0.1:8000";

function offlineAppShell() {
  return {
    name: "offline-app-shell",
    apply: "build",
    async generateBundle(_, bundle) {
      const assets = Object.keys(bundle)
        .filter((name) => name.startsWith("assets/") && /\.(?:js|css|woff2)$/.test(name))
        .sort()
        .map((name) => "/" + name);
      const [worker, manifest, html] = await Promise.all(
        ["./public/sw.js", "./public/manifest.webmanifest", "./index.html"]
          .map((path) => readFile(new URL(path, import.meta.url), "utf8")),
      );
      const buildId = createHash("sha256").update(JSON.stringify([assets, worker, manifest, html])).digest("hex").slice(0, 12);
      this.emitFile({
        type: "asset",
        fileName: "sw.js",
        source: worker.replace("/* BUILD_ASSETS */ []", JSON.stringify(assets)).replace("BUILD_ID", buildId),
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), offlineAppShell()],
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
