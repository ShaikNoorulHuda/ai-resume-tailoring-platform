import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    // Vitest's default include glob (**/*.{test,spec}.ts) also matches
    // e2e/*.spec.ts -- those are Playwright specs, not Vitest ones, and
    // calling Playwright's test() outside its own runner throws. Exclude
    // the whole e2e/ directory alongside Vitest's own default exclusions
    // (this replaces rather than appends to the default exclude list, so
    // node_modules/dist/etc. must stay listed explicitly).
    exclude: ["**/node_modules/**", "**/dist/**", "**/.{idea,git,cache,output,temp}/**", "e2e/**"],
  },
  resolve: { alias: { "@": "/src" } },
});
