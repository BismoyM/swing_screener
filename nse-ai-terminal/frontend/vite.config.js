import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 3000,
    host: true,
    // Vite 5 rejects any Host header it doesn't recognise with a 403 text page,
    // which in a browser is indistinguishable from the dashboard failing to load.
    // IPs and localhost are allowed by default; the box's own hostname is not.
    allowedHosts: [
      "Bismoydevbox",
      "bismoydevbox",
      "bismoydevbox.local",
    ],
  },
});
