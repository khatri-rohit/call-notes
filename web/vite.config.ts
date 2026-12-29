import path from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const root = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  base: "./",
  plugins: [react()],
  build: {
    outDir: path.resolve(root, "../src/callnotes/web"),
    emptyOutDir: true,
  },
  server: {
    fs: { allow: [path.resolve(root, "..")] },
  },
  resolve: {
    alias: {
      "@ui": path.resolve(root, "../src/callnotes/ui"),
    },
  },
});